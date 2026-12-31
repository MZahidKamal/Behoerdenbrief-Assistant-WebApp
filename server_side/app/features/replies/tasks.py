"""Background tasks of the `replies` feature (ARCHITECTURE §7.2).

The task gives the service everything from outside: the settings, the tools of
the step and the sessions. The service imports neither the worker nor the list of
all tools (RULES §4.2).
"""

from functools import partial
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import BackgroundWorkKind
from app.core.config import Settings, get_settings
from app.core.date_and_time import SystemClock
from app.core.encryption import EncryptionKeys
from app.core.letter_usage_limit import LetterUsageLimit
from app.core.repeated_save import MAX_SAVE_SECONDS
from app.core.search_rules import SearchRules
from app.features.replies.chat_answer_service import (
    ChatAnswerTools,
    answer_chat_message,
)
from app.features.replies.chat_loop_service import ChatStep
from app.features.replies.constants import (
    ANSWER_CHAT_MESSAGE_TASK_NAME,
    CREATE_REPLY_PREVIEW_TASK_NAME,
    ChatMessageErrorCode,
    ReplyPreviewErrorCode,
)
from app.features.replies.models import LetterChatMessage, ReplyPreview
from app.features.replies.reply_preview_service import (
    REPLY_PREVIEW_MODEL_TIME_LIMIT_SECONDS,
    ReplyPreviewTools,
    create_reply_preview,
)
from app.features.replies.reply_sources_service import (
    SOURCE_SEARCH_TIME_LIMIT_SECONDS,
    ReplySourceTools,
)
from app.integrations.embeddings.model import build_embedding_model
from app.integrations.llm.client import build_llm_client
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from app.integrations.llm.tool_calling import TOOL_LOOP_TIME_LIMIT_SECONDS
from app.tool_registry import tool_registry
from app.worker.background_tasks import create_background_task
from app.worker.celery_app import celery_app
from app.worker.task_base import get_worker_session_factory

# For reading before the loop, and for every try to save after it, at most 48
# seconds (`MAX_SAVE_SECONDS`). The loop ends by itself before, so its last error
# is saved as the right code.
CHAT_ANSWER_RESERVE_SECONDS: Final = 60
CHAT_ANSWER_TIMEOUT_SECONDS: Final = (
    int(TOOL_LOOP_TIME_LIMIT_SECONDS) + CHAT_ANSWER_RESERVE_SECONDS
)

# Both chats share one status column, so they are one kind of work. With a kind
# for each chat, the job for stuck work would start the wrong one (RULES §4.4,
# MEMORY D-274).
CHAT_ANSWER_WRITING = BackgroundWorkKind(
    name="chat_answer_writing",
    id_column=LetterChatMessage.id,
    status_column=LetterChatMessage.processing_status,
    start_count_column=LetterChatMessage.work_start_count,
    updated_at_column=LetterChatMessage.updated_at,
    error_code_column=LetterChatMessage.error_code,
    error_codes=frozenset(ChatMessageErrorCode),
)


def build_chat_answer_tools(settings: Settings) -> ChatAnswerTools:
    """Build the real outside parts of a chat answer. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        New parts for one run.
    """
    return ChatAnswerTools(
        session_factory=get_worker_session_factory(),
        # Later, so a missing setting ends as a failed answer.
        build_llm_client=partial(build_llm_client, settings),
        step_tools=tool_registry.get_step_tools(PromptStep.REPLY_CHAT_ANSWER),
        prompt_file=load_prompt_file(
            PromptStep.REPLY_CHAT_ANSWER, settings.prompt_version_reply_chat_answer
        ),
        explanation_chat_step=ChatStep(
            prompt_step=PromptStep.EXPLANATION_CHAT,
            step_tools=tool_registry.get_step_tools(PromptStep.EXPLANATION_CHAT),
            prompt_file=load_prompt_file(
                PromptStep.EXPLANATION_CHAT, settings.prompt_version_explanation_chat
            ),
        ),
        build_embedding_model=partial(build_embedding_model, settings),
        search_rules=SearchRules.from_settings(settings),
        search_results_limit=settings.tool_search_results_limit,
        history_message_limit=settings.reply_chat_history_messages,
        max_tool_rounds=settings.llm_max_tool_rounds,
        letter_usage_limit=LetterUsageLimit.from_settings(settings),
        encryption_keys=EncryptionKeys.from_settings(settings),
        clock=SystemClock(),
    )


async def _answer_message(
    database_session: AsyncSession, chat_message_id: UUID
) -> None:
    await answer_chat_message(
        database_session,
        chat_message_id,
        tools=build_chat_answer_tools(get_settings()),
    )


answer_waiting_chat_message = create_background_task(
    celery_app,
    name=ANSWER_CHAT_MESSAGE_TASK_NAME,
    work_kind=CHAT_ANSWER_WRITING,
    service_function=_answer_message,
    timeout_seconds=CHAT_ANSWER_TIMEOUT_SECONDS,
)

# For reading before the search, for the cost of a search that was stopped, for
# the check of up to three answers, and for the end of the work.
REPLY_PREVIEW_RESERVE_SECONDS: Final = 60
# 60 for the search, 360 for all calls of the model, two times 48 for every try to
# save (first the cost, then the preview), and the reserve: 576 seconds. Each part
# ends by itself before, so its error is saved as the right code.
REPLY_PREVIEW_TIMEOUT_SECONDS: Final = (
    int(
        SOURCE_SEARCH_TIME_LIMIT_SECONDS
        + REPLY_PREVIEW_MODEL_TIME_LIMIT_SECONDS
        + 2 * MAX_SAVE_SECONDS
    )
    + REPLY_PREVIEW_RESERVE_SECONDS
)

REPLY_PREVIEW_WRITING = BackgroundWorkKind(
    name="reply_preview_writing",
    id_column=ReplyPreview.id,
    status_column=ReplyPreview.generation_status,
    start_count_column=ReplyPreview.work_start_count,
    updated_at_column=ReplyPreview.updated_at,
    error_code_column=ReplyPreview.error_code,
    error_codes=frozenset(ReplyPreviewErrorCode),
)


def build_reply_preview_tools(settings: Settings) -> ReplyPreviewTools:
    """Build the real outside parts of a preview. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        New parts for one run.
    """
    clock = SystemClock()
    return ReplyPreviewTools(
        session_factory=get_worker_session_factory(),
        # Later, so a missing setting ends as a failed preview.
        build_llm_client=partial(build_llm_client, settings),
        prompt_file=load_prompt_file(
            PromptStep.REPLY_PREVIEW, settings.prompt_version_reply_preview
        ),
        source_tools=ReplySourceTools(
            session_factory=get_worker_session_factory(),
            build_embedding_model=partial(build_embedding_model, settings),
            search_rules=SearchRules.from_settings(settings),
            chunk_count=settings.retrieval_top_k,
            clock=clock,
        ),
        encryption_keys=EncryptionKeys.from_settings(settings),
        clock=clock,
    )


async def _create_preview(
    database_session: AsyncSession, reply_preview_id: UUID
) -> None:
    await create_reply_preview(
        database_session,
        reply_preview_id,
        tools=build_reply_preview_tools(get_settings()),
    )


create_waiting_reply_preview = create_background_task(
    celery_app,
    name=CREATE_REPLY_PREVIEW_TASK_NAME,
    work_kind=REPLY_PREVIEW_WRITING,
    service_function=_create_preview,
    timeout_seconds=REPLY_PREVIEW_TIMEOUT_SECONDS,
)
