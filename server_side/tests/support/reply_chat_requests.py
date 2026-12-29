"""Helpers for the tests of the reply chat (MEMORY D-178)."""

from uuid import UUID, uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.encryption import decrypt_text_column_value
from app.core.letter_usage_limit import LetterUsageLimit
from app.features.replies.constants import ChatMessageStatus, ChatSenderRole
from app.features.replies.models import LetterChatMessage
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.models import Transaction
from tests.factories.replies import build_chat_message
from tests.factories.transactions import build_token_usage
from tests.support.database_rows import save_and_commit_rows
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.encrypted_reply_rows import save_ready_preview
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    save_letter_user,
    save_ready_letter,
)

PREVIEW_TEXT = "উদ্দেশ্য: সময় বাড়ানো\nবিষয়বস্তু: আমি কাগজ পরে পাঠাব।\nসংযুক্তি: নেই"
OPEN_QUESTION = "আপনার মাসিক আয় কত?"
QUESTION_TEXT = "amar ay 450 euro, eta letter e add koro"

# A long number, so it is never by chance a part of a time or an id. It must not be
# in any answer of the app.
TEST_LETTER_USAGE_LIMIT = LetterUsageLimit(
    max_units=1_234_567_891, assumed_units_per_unclear_call=5_003
)

# Written out here, so a wrong sentence in the app fails a test.
REASON_PREVIEW = "The preview is not ready."
REASON_OPEN_ANSWER = "The previous answer is not finished yet."
REASON_GERMAN_LETTER = "The German letter is being written."
REASON_NOT_FAILED = "Only a failed answer at the end of the chat can be tried again."


async def save_letter_for_chat(
    engine: AsyncEngine, signing_key: ec.EllipticCurvePrivateKey
) -> tuple[UUID, dict[str, str], UUID]:
    """Save a user with a plan and a ready letter with a finished preview.

    The plan allows 9 questions for each letter.

    Args:
        engine: The engine for the TestDB.
        signing_key: The test signing key.

    Returns:
        The user id, the login header and the letter id.
    """
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT, [OPEN_QUESTION])
    return user_id, header, letter_id


async def save_answer_without_text(
    engine: AsyncEngine,
    letter_id: UUID,
    processing_status: str = ChatMessageStatus.FAILED,
    **column_values: object,
) -> UUID:
    """Save an answer that is waiting, running or failed.

    Args:
        engine: The engine for the TestDB.
        letter_id: The id of a saved letter.
        processing_status: The state of the answer, not `ready`.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The id of the answer.
    """
    answer_id = uuid4()
    await save_and_commit_rows(
        engine,
        build_chat_message(
            letter_id,
            ChatSenderRole.ASSISTANT,
            processing_status,
            **({"id": answer_id} | column_values),
        ),
    )
    return answer_id


async def save_used_tokens(
    engine: AsyncEngine,
    letter_id: UUID,
    *input_token_counts: int,
    operation_type: str = TokenUsageOperationType.EXPLANATION,
    **column_values: object,
) -> None:
    """Save one paid model call for each number, without any output tokens.

    Args:
        engine: The engine for the TestDB.
        letter_id: The id of a letter with a transaction.
        *input_token_counts: The input tokens of each call. They are also its
            units.
        operation_type: The step that made the calls.
        **column_values: Columns to set instead of the invented values.
    """
    async with create_session_factory(engine).begin() as session:
        transaction_id = (
            await session.scalars(
                select(Transaction.id).where(Transaction.letter_id == letter_id)
            )
        ).one()
        session.add_all(
            build_token_usage(
                transaction_id,
                operation_type,
                **({"input_tokens": count, "output_tokens": 0} | column_values),
            )
            for count in input_token_counts
        )


async def request_preview(
    client: httpx.AsyncClient, letter_id: object, header: dict[str, str]
) -> httpx.Response:
    """Ask for the preview of a letter, for the first time or again.

    Args:
        client: The client of the app.
        letter_id: The letter, also in a wrong form.
        header: The login header.

    Returns:
        The answer of the app.
    """
    return await client.post(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply/preview", headers=header
    )


async def send_question(
    client: httpx.AsyncClient,
    letter_id: UUID,
    header: dict[str, str],
    message_text: object = QUESTION_TEXT,
) -> httpx.Response:
    """Send a question to the reply chat.

    Args:
        client: The client of the app.
        letter_id: The letter.
        header: The login header.
        message_text: The value of the field, also a wrong one.

    Returns:
        The answer of the app.
    """
    return await client.post(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply/chat-messages",
        json={"message_text": message_text},
        headers=header,
    )


async def retry_answer(
    client: httpx.AsyncClient,
    letter_id: UUID,
    chat_message_id: UUID,
    header: dict[str, str],
) -> httpx.Response:
    """Ask for a new try of an answer.

    Args:
        client: The client of the app.
        letter_id: The letter.
        chat_message_id: The answer.
        header: The login header.

    Returns:
        The answer of the app.
    """
    return await client.post(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/reply/chat-messages/{chat_message_id}/retry",
        headers=header,
    )


def assert_invalid_state(response: httpx.Response, reason: str) -> None:
    """Check a refused action of the chat, with the rule that refused it.

    Args:
        response: The answer of the app.
        reason: The sentence that names the rule, one of the `REASON_` texts.
    """
    assert response.status_code == 409
    problem = response.json()
    assert problem.get("code") == "invalid_state"
    assert problem.get("detail") == reason


async def list_chat_rows(
    engine: AsyncEngine, letter_id: UUID
) -> list[LetterChatMessage]:
    """Read the saved messages of both chats of a letter.

    Args:
        engine: The engine for the TestDB.
        letter_id: The letter.

    Returns:
        The messages, the oldest first.
    """
    async with create_session_factory(engine)() as session:
        messages = await session.scalars(
            select(LetterChatMessage)
            .where(LetterChatMessage.letter_id == letter_id)
            .order_by(LetterChatMessage.message_sequence)
        )
        return list(messages)


def read_message_text(message: LetterChatMessage) -> str | None:
    """Decrypt the text of a saved message.

    Args:
        message: The message.

    Returns:
        The text, or `None` when the message has none.
    """
    return decrypt_text_column_value(
        message.message_text_encrypted,
        "letter_chat_messages",
        "message_text_encrypted",
        message.id,
        TEST_ENCRYPTION_KEYS,
    )
