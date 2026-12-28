"""The reply chat step: the first request to the model and the check of its answer.

The model can use three tools here. The loop that runs them is not in this
module. The preview is changed only by the tool `update_reply_preview`, never by
the answer (RAG §7.5).

An answer says what it is based on, and the user sees this. So the check never
guesses: an answer that names official sources without a real one is refused,
and the caller tries again (MEMORY D-336).

All functions are pure: no database and no call of a model. No log line and no
error holds a text of the chat (SECURITY §15).
"""

from collections.abc import Sequence
from uuid import UUID

from app.features.letters.answer_checks import (
    cut_text,
    has_enough_bengali,
    has_visible_text,
    keep_known_ids,
)
from app.features.replies.chat_answer_text import (
    NOT_FOUND_TEXT,
    names_emergency_number,
)
from app.features.replies.constants import (
    MAX_CHAT_ANSWER_CHARACTERS,
    REPLY_CHAT_MAX_OUTPUT_TOKENS,
    REPLY_CHAT_TEMPERATURE,
    REPLY_CHAT_TOOL_NAMES,
    ChatAnswerBasis,
)
from app.features.replies.reply_preview import build_open_question_blocks
from app.features.replies.schemas import ReplyChatAnswer, ReplyChatAnswerResult
from app.integrations.llm.answers import (
    LlmAnswerInvalidError,
    LlmAnswerProblem,
    build_answer_json_schema,
    parse_llm_answer,
    restore_answer_brackets,
)
from app.integrations.llm.base import (
    LlmRequest,
    LlmResult,
    LlmTextPart,
    LlmThinkingEffort,
    LlmToolDefinition,
    LlmUserMessage,
)
from app.integrations.llm.prompt_building import (
    ChatHistoryBlock,
    ChatMessage,
    DataBlock,
    DataBlockName,
    KnowledgeBlock,
    TextBlock,
    build_optional_text_blocks,
    build_user_message_text,
)
from app.integrations.llm.prompt_files import PromptFile


def list_source_texts(
    *,
    letter_text: str | None,
    knowledge_blocks: Sequence[KnowledgeBlock],
    earlier_messages: Sequence[ChatMessage],
    user_message: str,
    history_message_limit: int,
) -> tuple[str, ...]:
    """List the texts from which a date or a number may come into the preview.

    These are the texts of the first request without the preview and its questions,
    because those two change with every accepted call. The output of a tool is no
    source (MEMORY D-348).

    Args:
        letter_text: The stored text of all pages, or `None` for a composed letter.
        knowledge_blocks: The chunks of the explanation.
        earlier_messages: The messages before the new one, the oldest first.
        user_message: The new message.
        history_message_limit: How many of the earlier messages the model reads.

    Returns:
        Only texts that the model really gets.
    """
    return (
        *([] if letter_text is None else [letter_text]),
        *(text for block in knowledge_blocks for text in (block.title, block.text)),
        *(message.text for message in earlier_messages[-history_message_limit:]),
        user_message,
    )


def build_reply_chat_request(
    *,
    letter_text: str | None,
    knowledge_blocks: Sequence[KnowledgeBlock],
    reply_preview: str,
    open_questions: Sequence[str],
    earlier_messages: Sequence[ChatMessage],
    user_message: str,
    history_message_limit: int,
    tools: Sequence[LlmToolDefinition],
    prompt_file: PromptFile,
) -> LlmRequest:
    """Build the first request for one answer of the reply chat.

    A block without a text is left out, and the prompt says what this means.

    Args:
        letter_text: The stored text of all pages, or `None` for a composed
            letter (MEMORY D-255).
        knowledge_blocks: The chunks of the explanation; empty when there are
            none.
        reply_preview: The current preview. It is empty at the start of a
            composed letter.
        open_questions: The current list of open questions.
        earlier_messages: The messages of this chat before the new one, the
            oldest first. The new message is never one of them.
        user_message: The new message.
        history_message_limit: How many of the earlier messages the model reads,
            from the setting `REPLY_CHAT_HISTORY_MESSAGES`.
        tools: The definitions of the three tools of the step
            `reply_chat_answer`.
        prompt_file: The loaded prompt of the same step.

    Returns:
        The request. The model may ask for a tool.

    Raises:
        ValueError: The tools are not exactly the three of this step, the limit
            is below 1, or the new message is empty. All are mistakes in our
            code.
    """
    if {tool.name for tool in tools} != REPLY_CHAT_TOOL_NAMES:
        raise ValueError("The reply chat needs exactly its three tools.")
    # A limit of 0 would send the whole chat, because `[-0:]` is everything.
    if history_message_limit < 1:
        raise ValueError("The history needs a limit of at least one message.")

    data_blocks: list[DataBlock] = [
        *build_optional_text_blocks(DataBlockName.LETTER_TEXT, letter_text),
        *knowledge_blocks,
        *build_optional_text_blocks(DataBlockName.REPLY_PREVIEW, reply_preview),
        *build_open_question_blocks(open_questions),
    ]
    if earlier_messages:
        data_blocks.append(
            ChatHistoryBlock(messages=tuple(earlier_messages[-history_message_limit:]))
        )
    data_blocks.append(
        TextBlock(block_name=DataBlockName.USER_MESSAGE, text=user_message)
    )
    message_text = build_user_message_text(data_blocks)
    return LlmRequest(
        system_prompt=prompt_file.text,
        messages=(LlmUserMessage(parts=(LlmTextPart(text=message_text),)),),
        answer_json_schema=build_answer_json_schema(ReplyChatAnswer),
        temperature=REPLY_CHAT_TEMPERATURE,
        max_output_tokens=REPLY_CHAT_MAX_OUTPUT_TOKENS,
        thinking_effort=LlmThinkingEffort.LOW,
        tools=tuple(tools),
        tool_calls_allowed=True,
    )


def read_chat_answer(
    llm_result: LlmResult, known_ids: Sequence[UUID], *, has_new_preview: bool
) -> ReplyChatAnswerResult:
    """Read and check the last answer of the model.

    Args:
        llm_result: What the model gave back after its tool calls.
        known_ids: The ids that the model may name: first the knowledge blocks
            of the request, then the results of the searches in this run.
        has_new_preview: Whether a change of the preview was accepted in this run.

    Returns:
        The answer with only real sources.

    Raises:
        LlmAnswerInvalidError: The answer has a wrong form, or one of the checks
            of `check_chat_answer` failed.
    """
    answer = parse_llm_answer(llm_result, ReplyChatAnswer)
    return check_chat_answer(
        restore_answer_brackets(answer), known_ids, has_new_preview=has_new_preview
    )


def check_chat_answer(
    answer: ReplyChatAnswer, known_ids: Sequence[UUID], *, has_new_preview: bool
) -> ReplyChatAnswerResult:
    """Check the text of a chat answer and what it is based on.

    Args:
        answer: The answer in its right form.
        known_ids: The same as in `read_chat_answer`.
        has_new_preview: The same as in `read_chat_answer`.

    Returns:
        The checked result. With the basis `not_found`, it has our fixed text.

    Raises:
        LlmAnswerInvalidError: The basis is unknown, there is no text although the
            preview is not new, the text is not Bengali, or it needs a source and
            names no real one.
    """
    # No value is a careful choice here, so an unknown one is never replaced.
    basis_text = answer.answer_basis.strip().lower()
    if basis_text not in ChatAnswerBasis:
        raise LlmAnswerInvalidError(LlmAnswerProblem.UNKNOWN_BASIS)
    answer_basis = ChatAnswerBasis(basis_text)

    # The help in danger to life must never be hidden by a wrong basis.
    if answer_basis == ChatAnswerBasis.NOT_FOUND and not names_emergency_number(
        answer.answer_text
    ):
        answer_text = NOT_FOUND_TEXT
    else:
        answer_text = _check_answer_text(
            answer.answer_text, may_be_empty=has_new_preview
        )

    # "The letter says so" with a source beside it would be two answers.
    used_knowledge_ids: tuple[UUID, ...] = ()
    if answer_basis in {ChatAnswerBasis.OFFICIAL_SOURCES, ChatAnswerBasis.BOTH}:
        used_knowledge_ids = keep_known_ids(answer.used_knowledge_ids, known_ids)
        # Another basis would say something about the text that nobody checked.
        if not used_knowledge_ids:
            raise LlmAnswerInvalidError(LlmAnswerProblem.MISSING_SOURCE)

    return ReplyChatAnswerResult(
        answer_text=answer_text,
        answer_basis=answer_basis,
        used_knowledge_ids=used_knowledge_ids,
    )


def _check_answer_text(model_text: str, *, may_be_empty: bool) -> str:
    if not has_visible_text(model_text):
        if may_be_empty:
            # Our own code tells the user what has changed.
            return ""
        raise LlmAnswerInvalidError(LlmAnswerProblem.MISSING_TEXT)
    answer_text = cut_text(
        model_text.strip(), MAX_CHAT_ANSWER_CHARACTERS, "chat_answer.text"
    )
    if not has_enough_bengali(answer_text):
        raise LlmAnswerInvalidError(LlmAnswerProblem.NOT_BENGALI)
    return answer_text
