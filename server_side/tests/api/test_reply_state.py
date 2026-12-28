"""API tests: a user reads the state of the reply to an own letter (API_DESIGN §4.6)."""

import asyncio
import logging
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import ScalarSelect, delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_session_factory
from app.features.knowledge.constants import IndexingStatus, KnowledgeSourceType
from app.features.letters.constants import LetterProcessingStatus
from app.features.letters.models import Letter
from app.features.replies import repository
from app.features.replies.constants import (
    ChatAnswerBasis,
    ChatKind,
    ChatSenderRole,
    DeliveryMethod,
    DocumentStatus,
    EmailDeliveryStatus,
    GenerationStatus,
)
from app.features.replies.models import LetterChatMessage, ReplyPreview
from app.features.users.constants import AccountStatus
from tests.factories.authorities import build_authority
from tests.factories.knowledge import build_knowledge_chunk, build_knowledge_source
from tests.factories.replies import (
    INVENTED_REQUESTED_AT,
    build_chat_message,
    build_reply_document,
    build_reply_preview,
)
from tests.support.access_tokens import sign_access_token
from tests.support.authenticated_requests import (
    NOW,
    assert_problem,
    build_bearer_header,
    build_claims,
    save_user,
)
from tests.support.database_rows import save_and_commit_rows
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.encrypted_reply_rows import (
    save_ready_chat_message,
    save_ready_preview,
    save_user_messages,
)
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    save_letter,
    save_letter_user,
    save_ready_letter,
)
from tests.support.single_connection_pool import use_one_database_connection
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("replies")]

ROUTE_STORY = "API_DESIGN §4.6"
OWNERSHIP_STORY = "API_DESIGN §2.3"
PRIVACY_STORY = "SECURITY §15"

PREVIEW_TEXT = "উদ্দেশ্য: সময় বাড়ানো\nবিষয়বস্তু: আমি কাগজ পরে পাঠাব।\nসংযুক্তি: নেই"
OPEN_QUESTION = "আপনার মাসিক আয় কত?"
EMPTY_CHAT: dict[str, object] = {
    "user_messages_used": 0,
    "user_message_limit": 9,
    "is_usage_limit_reached": False,
    "messages": [],
}
EMPTY_STATE: dict[str, object] = {
    "preview": None,
    "chat": EMPTY_CHAT,
    "draft": None,
    "versions": [],
}


@pytest.fixture(autouse=True)
def _use_test_encryption_keys(access_level_application: FastAPI) -> None:
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS


async def _get_reply(
    client: httpx.AsyncClient, letter_id: UUID, header: dict[str, str]
) -> httpx.Response:
    return await client.get(f"{LETTERS_ROUTE_PATH}/{letter_id}/reply", headers=header)


async def _save_chunk(engine: AsyncEngine) -> UUID:
    authority = build_authority()
    await save_and_commit_rows(engine, authority)
    source = build_knowledge_source(
        authority.id, KnowledgeSourceType.TEXT, IndexingStatus.PENDING
    )
    await save_and_commit_rows(engine, source)
    chunk = build_knowledge_chunk(source)
    await save_and_commit_rows(engine, chunk)
    return chunk.id


def _build_source(chunk_id: UUID, title: str, url: str | None) -> dict[str, Any]:
    return {"knowledge_chunk_id": str(chunk_id), "title": title, "url": url}


# --- The form of the answer ---


async def test_reply_state_shows_exactly_the_planned_fields(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: everything that a reply can have. The versions are saved in the
    # wrong order, and one of the two sources does not exist any more.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    text_changed_at = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)
    await save_ready_preview(
        engine,
        letter_id,
        PREVIEW_TEXT,
        [OPEN_QUESTION],
        text_changed_at=text_changed_at,
    )
    question_id = await save_ready_chat_message(
        engine, letter_id, ChatSenderRole.USER, "amar ay 450 euro", created_at=NOW
    )
    chunk_id = await _save_chunk(engine)
    answer_id = await save_ready_chat_message(
        engine,
        letter_id,
        ChatSenderRole.ASSISTANT,
        "ধন্যবাদ, যোগ করেছি।",
        created_at=NOW,
        preview_was_updated=True,
        answer_basis=ChatAnswerBasis.BOTH,
        source_references=[
            _build_source(chunk_id, "Erste Quelle", "https://example.invalid/1"),
            _build_source(uuid4(), "Zweite Quelle", None),
        ],
    )
    # A message of the letter chat counts, but this answer does not show it.
    await save_ready_chat_message(
        engine,
        letter_id,
        ChatSenderRole.USER,
        "Frage zum Brief",
        chat_kind=ChatKind.EXPLANATION,
    )
    draft = build_reply_document(letter_id)
    second_version = build_reply_document(
        letter_id,
        DocumentStatus.LOCKED,
        version_number=2,
        delivery_method=DeliveryMethod.EMAIL,
        email_delivery_status=EmailDeliveryStatus.QUEUED,
        locked_at=datetime(2026, 11, 5, 8, 0, tzinfo=UTC),
    )
    first_version = build_reply_document(
        letter_id, DocumentStatus.SENT, sent_on=date(2026, 11, 4)
    )
    await save_and_commit_rows(engine, draft)
    await save_and_commit_rows(engine, second_version)
    await save_and_commit_rows(engine, first_version)

    # Act
    response = await _get_reply(server_error_client, letter_id, header)

    # Assert: no sequence, no path, no German text and no token count.
    assert response.status_code == 200
    assert response.json() == {
        "preview": {
            "generation_status": "ready",
            "error_code": None,
            "preview_text": PREVIEW_TEXT,
            "open_questions": [OPEN_QUESTION],
            "updated_at": "2026-11-03T09:00:00Z",
        },
        "chat": {
            "user_messages_used": 2,
            "user_message_limit": 9,
            "is_usage_limit_reached": False,
            "messages": [
                {
                    "id": str(question_id),
                    "sender_role": "user",
                    "message_text": "amar ay 450 euro",
                    "processing_status": "ready",
                    "error_code": None,
                    "preview_was_updated": False,
                    "answer_basis": None,
                    "sources": [],
                    "created_at": "2026-12-05T12:00:00Z",
                },
                {
                    "id": str(answer_id),
                    "sender_role": "assistant",
                    "message_text": "ধন্যবাদ, যোগ করেছি।",
                    "processing_status": "ready",
                    "error_code": None,
                    "preview_was_updated": True,
                    "answer_basis": "both",
                    "sources": [
                        {
                            "title": "Erste Quelle",
                            "url": "https://example.invalid/1",
                            "is_still_available": True,
                        },
                        {
                            "title": "Zweite Quelle",
                            "url": None,
                            "is_still_available": False,
                        },
                    ],
                    "created_at": "2026-12-05T12:00:00Z",
                },
            ],
        },
        "draft": {
            "id": str(draft.id),
            "generation_status": "ready",
            "error_code": None,
            "is_outdated": False,
            "generation_requested_at": "2026-11-03T09:30:00Z",
        },
        "versions": [
            {
                "id": str(first_version.id),
                "version_number": 1,
                "document_status": "sent",
                "delivery_method": "download",
                "locked_at": "2026-11-03T10:00:00Z",
                "email_delivery_status": None,
                "sent_on": "2026-11-04",
            },
            {
                "id": str(second_version.id),
                "version_number": 2,
                "document_status": "locked",
                "delivery_method": "email",
                "locked_at": "2026-11-05T08:00:00Z",
                "email_delivery_status": "queued",
                "sent_on": None,
            },
        ],
    }


async def test_reply_state_is_empty_for_a_ready_letter_without_a_reply(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id = await save_ready_letter(test_database_engine, user_id)

    response = await _get_reply(server_error_client, letter_id, header)

    assert response.status_code == 200
    assert response.json() == EMPTY_STATE


@pytest.mark.parametrize(
    "processing_status",
    [
        LetterProcessingStatus.QUEUED,
        LetterProcessingStatus.PROCESSING,
        LetterProcessingStatus.FAILED,
    ],
)
async def test_reply_state_is_empty_while_the_letter_is_not_ready(
    processing_status: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: rows of an earlier run. A used message stays used.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id, _ = await save_letter(engine, user_id, processing_status)
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT)
    await save_user_messages(engine, letter_id, 1)
    await save_and_commit_rows(
        engine,
        build_reply_document(letter_id),
        build_reply_document(letter_id, DocumentStatus.LOCKED),
    )

    # Act
    response = await _get_reply(server_error_client, letter_id, header)

    # Assert
    assert response.status_code == 200
    assert response.json() == EMPTY_STATE | {
        "chat": EMPTY_CHAT | {"user_messages_used": 1}
    }


@pytest.mark.parametrize(
    ("generation_status", "error_code"),
    [
        (GenerationStatus.QUEUED, None),
        (GenerationStatus.PROCESSING, None),
        (GenerationStatus.FAILED, "llm_unavailable"),
    ],
)
async def test_reply_state_shows_unfinished_work_without_a_text(
    generation_status: str,
    error_code: str | None,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: the preview, one answer and the draft have the same state.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    await save_and_commit_rows(
        engine,
        build_reply_preview(letter_id, generation_status, error_code=error_code),
        build_chat_message(
            letter_id,
            ChatSenderRole.ASSISTANT,
            generation_status,
            error_code=error_code,
        ),
        build_reply_document(
            letter_id, generation_status=generation_status, error_code=error_code
        ),
    )

    # Act
    response = await _get_reply(server_error_client, letter_id, header)

    # Assert
    answer = response.json()
    assert answer.get("preview") == {
        "generation_status": generation_status,
        "error_code": error_code,
        "preview_text": None,
        "open_questions": [],
        "updated_at": None,
    }
    [message] = answer.get("chat").get("messages")
    assert message.get("processing_status") == generation_status
    assert message.get("error_code", "missing") == error_code
    assert message.get("message_text", "missing") is None
    assert message.get("answer_basis", "missing") is None
    draft = answer.get("draft")
    assert draft.get("generation_status") == generation_status
    assert draft.get("error_code", "missing") == error_code
    # Without a text of the preview, nothing can be newer than the draft.
    assert draft.get("is_outdated") is False


@pytest.mark.parametrize(
    ("seconds_after_request", "is_outdated"),
    [
        pytest.param(-1, False, id="before"),
        pytest.param(0, False, id="same moment"),
        pytest.param(1, True, id="after"),
    ],
)
async def test_draft_is_outdated_only_when_the_text_changed_later(
    seconds_after_request: int,
    is_outdated: bool,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD R-05")

    # Arrange: `updated_at` of the preview is the time of this test, so always
    # later than the request. It must not count (MEMORY D-336).
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    changed_at = INVENTED_REQUESTED_AT + timedelta(seconds=seconds_after_request)
    await save_ready_preview(
        engine, letter_id, PREVIEW_TEXT, text_changed_at=changed_at
    )
    await save_and_commit_rows(engine, build_reply_document(letter_id))

    # Act
    response = await _get_reply(server_error_client, letter_id, header)

    # Assert
    assert response.json().get("draft").get("is_outdated") is is_outdated


async def test_messages_keep_the_order_of_the_chat_when_their_times_do_not(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-336")

    # Arrange: neither the id nor the time gives the right order, also not the
    # newest time first.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    message_ids = [
        UUID("cccccccc-0000-4000-8000-000000000003"),
        UUID("aaaaaaaa-0000-4000-8000-000000000001"),
        UUID("bbbbbbbb-0000-4000-8000-000000000002"),
    ]
    times = [NOW, NOW - timedelta(hours=2), NOW - timedelta(hours=1)]
    for message_id, created_at in zip(message_ids, times, strict=True):
        await save_ready_chat_message(
            engine,
            letter_id,
            ChatSenderRole.USER,
            "Frage",
            message_id=message_id,
            created_at=created_at,
        )

    # Act
    response = await _get_reply(server_error_client, letter_id, header)

    # Assert
    messages = response.json().get("chat").get("messages")
    assert [message.get("id") for message in messages] == [
        str(message_id) for message_id in message_ids
    ]


async def test_used_messages_count_only_questions_of_this_letter(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §4.5")

    # Arrange: two questions and an answer here, three questions elsewhere.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    other_letter_id = await save_ready_letter(engine, user_id)
    await save_user_messages(engine, letter_id, 2)
    await save_ready_chat_message(engine, letter_id, ChatSenderRole.ASSISTANT, "উত্তর")
    await save_user_messages(engine, other_letter_id, 3)

    # Act
    response = await _get_reply(server_error_client, letter_id, header)

    # Assert
    chat = response.json().get("chat")
    assert chat.get("user_messages_used") == 2
    assert len(chat.get("messages")) == 3


# --- Who can read it ---


async def test_reply_state_hides_letters_that_the_user_does_not_have(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)

    # Arrange: a letter of another user, a deleted one and an unknown id.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    other_user_id, other_header = await save_letter_user(engine, signing_key)
    foreign_id = await save_ready_letter(engine, other_user_id)
    await save_ready_preview(engine, foreign_id, PREVIEW_TEXT)
    deleted_id = await save_ready_letter(engine, user_id)
    async with engine.begin() as connection:
        await connection.execute(delete(Letter).where(Letter.id == deleted_id))

    # Act
    responses = [
        await _get_reply(server_error_client, letter_id, header)
        for letter_id in (foreign_id, deleted_id, uuid4())
    ]
    owner_response = await _get_reply(server_error_client, foreign_id, other_header)

    # Assert: the answers differ only in the address of the request.
    for response in responses:
        assert_problem(response, 404, "not_found", "Letter not found")
    bodies = [response.json() for response in responses]
    for body in bodies:
        body.pop("instance", None)
    assert bodies[0] == bodies[1] == bodies[2]
    assert owner_response.json().get("preview").get("preview_text") == PREVIEW_TEXT


async def test_reply_state_works_for_a_read_only_account(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD B-09")
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key, is_read_only=True)
    letter_id = await save_ready_letter(engine, user_id)
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT)
    await save_user_messages(engine, letter_id, 1)

    response = await _get_reply(server_error_client, letter_id, header)

    # Without a plan there is no limit to show, as in the billing overview.
    assert response.status_code == 200
    assert response.json().get("preview").get("preview_text") == PREVIEW_TEXT
    chat = response.json().get("chat")
    assert chat.get("user_messages_used") == 1
    assert chat.get("user_message_limit", "missing") is None


@pytest.mark.parametrize(
    "account_status", [AccountStatus.DELETED, AccountStatus.PURGED]
)
async def test_reply_state_refuses_a_deleted_account(
    account_status: AccountStatus,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")
    user_id = await save_user(test_database_engine, account_status)
    letter_id, _ = await save_letter(test_database_engine, user_id)
    access_token = sign_access_token(build_claims(user_id), signing_key)

    response = await _get_reply(
        server_error_client, letter_id, build_bearer_header(access_token)
    )

    assert_problem(response, 403, "account_deleted", "Account deleted")


async def test_reply_state_refuses_a_stranger(
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await _get_reply(server_error_client, uuid4(), {})

    assert_problem(response, 401, "authentication_required", "Authentication required")


# --- How it reads ---


async def test_reply_state_needs_the_same_queries_for_more_rows(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: the first request also saves the last activity, so it is not
    # counted.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT)
    await _get_reply(server_error_client, letter_id, header)

    async def save_answer_and_version(number: int) -> None:
        await save_user_messages(engine, letter_id, 1)
        await save_ready_chat_message(
            engine,
            letter_id,
            ChatSenderRole.ASSISTANT,
            "উত্তর",
            answer_basis=ChatAnswerBasis.OFFICIAL_SOURCES,
            source_references=[
                _build_source(uuid4(), f"Quelle {position}", None)
                for position in range(number)
            ],
        )
        await save_and_commit_rows(
            engine,
            build_reply_document(
                letter_id, DocumentStatus.LOCKED, version_number=number
            ),
        )

    # Act
    await save_answer_and_version(1)
    with record_sql_statements(engine, "SELECT") as statements_for_one:
        await _get_reply(server_error_client, letter_id, header)
    for number in range(2, 6):
        await save_answer_and_version(number)
    with record_sql_statements(engine, "SELECT") as statements_for_five:
        response = await _get_reply(server_error_client, letter_id, header)

    # Assert: the login check asks for the account and its 2FA. The other eight
    # are the letter, the plan, the used messages, the preview, the messages,
    # the documents, the chunks and the used AI work.
    assert len(response.json().get("versions")) == 5
    assert len(statements_for_one) == 2 + 8
    assert len(statements_for_five) == len(statements_for_one)


async def test_reply_state_is_one_picture_of_the_database(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: after the preview was read, another transaction saves an answer
    # that says "I changed the preview", together with the changed preview.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT)
    find_preview = repository.find_reply_preview

    async def find_preview_then_change_it(
        session: AsyncSession, own_letter_id: ScalarSelect[UUID]
    ) -> ReplyPreview | None:
        preview = await find_preview(session, own_letter_id)
        await save_ready_chat_message(
            engine,
            letter_id,
            ChatSenderRole.ASSISTANT,
            "উত্তর",
            preview_was_updated=True,
        )
        return preview

    monkeypatch.setattr(repository, "find_reply_preview", find_preview_then_change_it)

    # Act
    first_response = await _get_reply(server_error_client, letter_id, header)
    monkeypatch.undo()
    async with create_session_factory(engine)() as session:
        saved_messages = (await session.scalars(select(LetterChatMessage))).all()

    # Assert: the change is really saved, but this answer does not mix both.
    assert len(saved_messages) == 1
    assert first_response.json().get("chat").get("messages") == []


async def test_reply_state_does_not_wait_for_a_locked_letter(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ROUTE_STORY)

    # Arrange: the worker holds the letter and the preview.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    await save_ready_preview(engine, letter_id, PREVIEW_TEXT)

    async with create_session_factory(engine)() as other_session:
        await other_session.execute(select(Letter.id).with_for_update())
        await other_session.execute(select(ReplyPreview.id).with_for_update())

        # Act
        async with asyncio.timeout(10):
            response = await _get_reply(server_error_client, letter_id, header)

    # Assert
    assert response.status_code == 200


async def test_reply_state_needs_only_one_database_connection(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-344")

    # Arrange: the login check and the reading use two sessions, but the first
    # one must give its connection back before the second one starts.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)

    # Act
    async with use_one_database_connection(access_level_application, engine):
        response = await _get_reply(server_error_client, letter_id, header)

    # Assert
    assert response.status_code == 200
    assert response.json() == EMPTY_STATE


# --- A value that cannot be decrypted ---


@pytest.mark.parametrize(
    "broken_part", ["preview_text", "open_questions", "message_text"]
)
async def test_reply_state_fails_without_a_text_when_one_value_is_broken(
    broken_part: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    # Arrange: one value was encrypted for another row.
    engine = test_database_engine
    user_id, header = await save_letter_user(engine, signing_key)
    letter_id = await save_ready_letter(engine, user_id)
    broken_columns: Mapping[str, dict[str, Any]] = {
        "preview_text": {"bengali_preview_encrypted": b"\x01broken value"},
        "open_questions": {"open_questions_encrypted": b"\x01broken value"},
        "message_text": {"message_text_encrypted": b"\x01broken value"},
    }
    preview_columns = {} if broken_part == "message_text" else broken_columns
    await save_ready_preview(
        engine,
        letter_id,
        PREVIEW_TEXT,
        [OPEN_QUESTION],
        **preview_columns.get(broken_part, {}),
    )
    message_columns = broken_columns if broken_part == "message_text" else {}
    await save_ready_chat_message(
        engine, letter_id, ChatSenderRole.USER, "Geheime Frage"
    )
    await save_ready_chat_message(
        engine,
        letter_id,
        ChatSenderRole.USER,
        "Zweite Frage",
        **message_columns.get(broken_part, {}),
    )

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await _get_reply(server_error_client, letter_id, header)

    # Assert
    assert response.status_code == 500
    assert response.json().get("code") == "internal_error"
    logged_values = " ".join(str(vars(record)) for record in caplog.records)
    # One line of the preview: `str` would write its line breaks as `\n`.
    preview_line = PREVIEW_TEXT.splitlines()[1]
    for text in (preview_line, OPEN_QUESTION, "Geheime Frage", "Zweite Frage"):
        assert text not in logged_values
        assert text not in response.text
