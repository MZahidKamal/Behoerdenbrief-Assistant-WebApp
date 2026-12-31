"""Helpers for the tests of the letter chat (MEMORY D-178)."""

from typing import Any
from uuid import UUID

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.letters.constants import LetterKind
from app.features.letters.models import Letter
from app.features.replies.constants import ChatKind, ChatSenderRole
from tests.support.encrypted_reply_rows import save_ready_chat_message
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    save_letter_user,
    save_ready_letter,
)

EXPLANATION_QUESTION = "chithi ta te ki lekha ache? 720 euro keno?"

# Written out here, so a wrong sentence in the app fails a test.
REASON_NO_TEXT = "A letter without a text has no letter chat."


async def save_letter_without_reply(
    engine: AsyncEngine, signing_key: ec.EllipticCurvePrivateKey
) -> tuple[UUID, dict[str, str], UUID]:
    """Save a user with a plan and a ready, uploaded letter without any reply.

    The plan allows 9 questions for each letter.

    Args:
        engine: The engine for the TestDB.
        signing_key: The test signing key.

    Returns:
        The user id, the login header and the letter id.
    """
    user_id, header = await save_letter_user(engine, signing_key)
    return user_id, header, await save_ready_letter(engine, user_id)


async def save_composed_letter(engine: AsyncEngine, user_id: UUID) -> UUID:
    """Save a letter that the user has made from a case.

    Args:
        engine: The engine for the TestDB.
        user_id: The owner.

    Returns:
        The letter id.
    """
    letter_id = await save_ready_letter(engine, user_id)
    async with engine.begin() as connection:
        await connection.execute(
            update(Letter)
            .where(Letter.id == letter_id)
            .values(
                letter_kind=LetterKind.COMPOSED,
                extracted_text_encrypted=None,
                letter_date=None,
            )
        )
    return letter_id


def read_explanation_chat(response: httpx.Response) -> dict[str, Any]:
    """Take the letter chat out of the answer with a letter.

    Args:
        response: The answer of the app.

    Returns:
        The chat, or an empty value without one, so the test fails on its own
        check.
    """
    chat: dict[str, Any] | None = response.json().get("explanation_chat")
    return chat or {}


async def save_explanation_questions(
    engine: AsyncEngine, letter_id: UUID, count: int
) -> None:
    """Save several questions of the user in the letter chat.

    Args:
        engine: The engine for the TestDB.
        letter_id: The id of a saved letter.
        count: How many questions.
    """
    for number in range(count):
        await save_ready_chat_message(
            engine,
            letter_id,
            ChatSenderRole.USER,
            f"Brieffrage {number}",
            chat_kind=ChatKind.EXPLANATION,
        )


async def send_explanation_question(
    client: httpx.AsyncClient,
    letter_id: UUID,
    header: dict[str, str],
    message_text: object = EXPLANATION_QUESTION,
) -> httpx.Response:
    """Send a question to the letter chat.

    Args:
        client: The client of the app.
        letter_id: The letter.
        header: The login header.
        message_text: The value of the field, also a wrong one.

    Returns:
        The answer of the app.
    """
    return await client.post(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/explanation/chat-messages",
        json={"message_text": message_text},
        headers=header,
    )


async def retry_explanation_answer(
    client: httpx.AsyncClient,
    letter_id: UUID,
    chat_message_id: UUID,
    header: dict[str, str],
) -> httpx.Response:
    """Ask for a new try of an answer of the letter chat.

    Args:
        client: The client of the app.
        letter_id: The letter.
        chat_message_id: The answer.
        header: The login header.

    Returns:
        The answer of the app.
    """
    return await client.post(
        f"{LETTERS_ROUTE_PATH}/{letter_id}/explanation/chat-messages/"
        f"{chat_message_id}/retry",
        headers=header,
    )


async def read_letter(
    client: httpx.AsyncClient, letter_id: UUID, header: dict[str, str]
) -> httpx.Response:
    """Read one letter with its letter chat.

    Args:
        client: The client of the app.
        letter_id: The letter.
        header: The login header.

    Returns:
        The answer of the app.
    """
    return await client.get(f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=header)
