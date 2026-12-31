"""What both chats of a letter share when the model answers (ARCHITECTURE §7.2).

Only the worker uses this module. It reads what every answer needs, and it runs
the loop with the tools. What the model gets in its first request is decided by
the module of each chat. This module locks nothing and saves no answer.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.date_and_time import Clock
from app.core.encryption import EncryptionKeys, decrypt_text_column_value
from app.core.letter_usage_limit import LetterUsageLimit
from app.core.reply_preview_holder import ReplyPreviewHolder
from app.core.search_rules import SearchRules
from app.features.knowledge.knowledge_block_service import (
    build_searched_blocks,
    load_knowledge_blocks,
)
from app.features.knowledge.tools import SearchOfficialSourcesToolOutput
from app.features.letters.chat_letter_service import LetterForChat, find_letter_for_chat
from app.features.replies import repository
from app.features.replies.models import LetterChatMessage
from app.features.replies.reply_chat_answer import read_chat_answer
from app.features.replies.schemas import ReplyChatAnswerResult
from app.features.replies.tools import UpdateReplyPreviewToolOutput
from app.features.transactions import service as transactions_service
from app.features.transactions.constants import ToolCallOperationType
from app.features.transactions.tool_loop_recorder import TransactionToolLoopRecorder
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.base import LlmRequest, LlmResult
from app.integrations.llm.client import LlmClient
from app.integrations.llm.prompt_building import (
    ChatMessage,
    ChatMessageRole,
    KnowledgeBlock,
)
from app.integrations.llm.prompt_files import PromptFile, PromptStep
from app.integrations.llm.tool_calling import (
    SuccessfulToolRun,
    ToolLoopResult,
    run_tool_calling_loop,
)
from app.integrations.llm.tools import (
    StepTools,
    ToolResources,
    ToolScope,
    TransactionTokenPayer,
)


# `repr=False`: the parts hold keys (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class ChatLoopTools:
    """With what the loop of both chats works.

    Attributes:
        session_factory: Opens the sessions beside the one of the work. Up to
            three are open at the same time: loop, tool and saved cost.
        build_llm_client: Builds the client of the model.
        build_embedding_model: Builds the model for the search tool.
        search_rules: The numbers of the search.
        search_results_limit: How many chunks one search gives.
        history_message_limit: How many earlier messages the model reads.
        max_tool_rounds: How many rounds with tools the loop has.
        letter_usage_limit: How much AI work the letter may use.
        encryption_keys: The keys for the texts.
        clock: Tells the current time.
    """

    session_factory: async_sessionmaker[AsyncSession]
    build_llm_client: Callable[[], LlmClient]
    build_embedding_model: Callable[[], EmbeddingModel]
    search_rules: SearchRules
    search_results_limit: int
    history_message_limit: int
    max_tool_rounds: int
    letter_usage_limit: LetterUsageLimit
    encryption_keys: EncryptionKeys
    clock: Clock


# `repr=False`: a prompt never belongs into a log.
@dataclass(frozen=True, kw_only=True, repr=False)
class ChatStep:
    """What the model may do in one chat.

    Attributes:
        prompt_step: The step. It also chooses the model.
        step_tools: The tools of this step, and no other ones.
        prompt_file: The prompt of the same step.
    """

    prompt_step: PromptStep
    step_tools: StepTools
    prompt_file: PromptFile


# `repr=False`: the data are the texts of the user.
@dataclass(frozen=True, kw_only=True, repr=False)
class ChatSnapshot:
    """What every answer needs, read at one moment.

    Attributes:
        letter_id: The letter.
        letter: Its owner, its authority, its text and the sources of its
            explanation.
        transaction_id: The transaction that counts the AI work.
        is_usage_limit_reached: Whether the letter may cost nothing more.
        work_start_count: The start of the work that this run belongs to.
        question_text: The question to answer.
        earlier_messages: The messages of the same chat before the question, the
            oldest first.
        knowledge_blocks: The sources of the explanation.
    """

    letter_id: UUID
    letter: LetterForChat
    transaction_id: UUID
    is_usage_limit_reached: bool
    work_start_count: int
    question_text: str
    earlier_messages: tuple[ChatMessage, ...]
    knowledge_blocks: tuple[KnowledgeBlock, ...]


async def read_chat_snapshot(
    session: AsyncSession, answer: LetterChatMessage, tools: ChatLoopTools
) -> ChatSnapshot:
    """Read what the answer of either chat needs.

    Args:
        session: The session of the snapshot. It is only read.
        answer: The waiting answer. Only messages of its own chat are read.
        tools: With what the loop works.

    Returns:
        The decrypted data.

    Raises:
        RuntimeError: The letter has no transaction.
        DecryptionFailedError: One stored text cannot be read.
    """
    encryption_keys = tools.encryption_keys
    letter = await find_letter_for_chat(
        session, letter_id=answer.letter_id, encryption_keys=encryption_keys
    )
    # The foreign key deletes the chat together with its letter.
    letter = cast(LetterForChat, letter)

    # The last one is the question. It does not count as history.
    *earlier_messages, question = await repository.list_ready_messages_before(
        session, answer, tools.history_message_limit + 1
    )
    transaction_id = await transactions_service.get_transaction_id_of_letter(
        session, answer.letter_id
    )
    return ChatSnapshot(
        letter_id=answer.letter_id,
        letter=letter,
        transaction_id=transaction_id,
        is_usage_limit_reached=await transactions_service.is_usage_limit_reached(
            session, transaction_id, tools.letter_usage_limit
        ),
        work_start_count=answer.work_start_count,
        question_text=_decrypt_message(question, encryption_keys),
        earlier_messages=tuple(
            ChatMessage(
                role=ChatMessageRole(message.sender_role),
                text=_decrypt_message(message, encryption_keys),
            )
            for message in earlier_messages
        ),
        knowledge_blocks=await load_knowledge_blocks(session, letter.source_chunk_ids),
    )


def _decrypt_message(
    message: LetterChatMessage, encryption_keys: EncryptionKeys
) -> str:
    return decrypt_text_column_value(
        # A finished message always has a text (`text_set_exactly_when_ready`).
        cast(bytes, message.message_text_encrypted),
        LetterChatMessage.__tablename__,
        "message_text_encrypted",
        message.id,
        encryption_keys,
    )


async def run_chat_loop(
    first_request: LlmRequest,
    *,
    snapshot: ChatSnapshot,
    step: ChatStep,
    tools: ChatLoopTools,
    reply_preview_holder: ReplyPreviewHolder | None,
) -> ToolLoopResult[ReplyChatAnswerResult]:
    """Let the model work until it has an answer that passes the check.

    Args:
        first_request: The first request, from the module of the chat.
        snapshot: The data of the answer.
        step: What the model may do in this chat.
        tools: With what the loop works.
        reply_preview_holder: The preview that the model may change, or `None`
            in a chat that never changes it.

    Returns:
        The checked answer and the tool calls that worked. The cost is saved.

    Raises:
        LlmStepFailedError: The model gave no usable answer.
    """

    def read_answer(
        llm_result: LlmResult, successful_runs: tuple[SuccessfulToolRun, ...]
    ) -> ReplyChatAnswerResult:
        known_blocks = list_known_blocks(snapshot, successful_runs)
        return read_chat_answer(
            llm_result,
            [block.chunk_id for block in known_blocks],
            has_new_preview=any(
                isinstance(run.output, UpdateReplyPreviewToolOutput)
                for run in successful_runs
            ),
        )

    async def is_cost_limit_reached() -> bool:
        # A new session each time: it must see the cost of the round before.
        async with tools.session_factory() as session:
            return await transactions_service.is_usage_limit_reached(
                session, snapshot.transaction_id, tools.letter_usage_limit
            )

    # The session of the work is already in a transaction, so the loop needs
    # its own one. The tools only read with it.
    async with tools.session_factory() as loop_session:
        return await run_tool_calling_loop(
            tools.build_llm_client(),
            step.prompt_step,
            first_request,
            read_answer,
            step_tools=step.step_tools,
            scope=ToolScope(
                user_id=snapshot.letter.user_id,
                letter_id=snapshot.letter_id,
                authority_id=snapshot.letter.authority_id,
                token_payer=TransactionTokenPayer(
                    transaction_id=snapshot.transaction_id
                ),
            ),
            resources=ToolResources(
                database_session=loop_session,
                session_factory=tools.session_factory,
                clock=tools.clock,
                build_embedding_model=tools.build_embedding_model,
                search_rules=tools.search_rules,
                search_results_limit=tools.search_results_limit,
                encryption_keys=tools.encryption_keys,
                reply_preview_holder=reply_preview_holder,
            ),
            recorder=TransactionToolLoopRecorder(
                session_factory=tools.session_factory,
                transaction_id=snapshot.transaction_id,
                operation_type=ToolCallOperationType.CHAT_ANSWER,
                prompt_version=step.prompt_file.prompt_version,
            ),
            max_tool_rounds=tools.max_tool_rounds,
            is_cost_limit_reached=is_cost_limit_reached,
        )


def list_known_blocks(
    snapshot: ChatSnapshot, tool_runs: Sequence[SuccessfulToolRun]
) -> tuple[KnowledgeBlock, ...]:
    """List the sources that the model has really seen.

    Args:
        snapshot: The data of the answer.
        tool_runs: The tool calls that worked.

    Returns:
        First the given sources, then the found ones.
    """
    search_outputs = [
        run.output
        for run in tool_runs
        if isinstance(run.output, SearchOfficialSourcesToolOutput)
    ]
    return (*snapshot.knowledge_blocks, *build_searched_blocks(search_outputs))
