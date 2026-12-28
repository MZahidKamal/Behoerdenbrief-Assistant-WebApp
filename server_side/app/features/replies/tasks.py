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
from app.core.search_rules import SearchRules
from app.features.replies.chat_answer_service import (
    ChatAnswerTools,
    answer_chat_message,
)
from app.features.replies.constants import (
    ANSWER_CHAT_MESSAGE_TASK_NAME,
    ChatMessageErrorCode,
)
from app.features.replies.models import LetterChatMessage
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
