"""Integration tests: the table `letter_chat_messages` (T-246) on the TestDB.

Most tests write rows through the model `LetterChatMessage` with a real
session, so the model and the migration are checked together. A refused row must
name its own constraint, so a test can never pass because of another error.
"""

import asyncio
from enum import StrEnum
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.background_work import (
    BackgroundWorkKind,
    claim_background_work,
    do_background_work,
)
from app.core.database import Base, create_session_factory
from app.features.letters.models import Letter
from app.features.replies.constants import (
    ChatAnswerBasis,
    ChatKind,
    ChatMessageErrorCode,
    ChatMessageStatus,
    ChatSenderRole,
)
from app.features.replies.models import LetterChatMessage
from tests.factories.letters import INVENTED_ENCRYPTED_VALUE
from tests.factories.replies import (
    build_chat_message,
    build_chat_message_column_values,
)
from tests.support.database_rows import add_and_flush, add_new_letter, count_rows
from tests.support.default_rights import (
    DATA_API_ROLE_NAMES,
    read_sequence_rights,
    read_table_rights,
)
from tests.support.migrations import open_default_rights_at_revision
from tests.support.sessions_at_once import (
    MAXIMUM_WAIT_SECONDS,
    run_second_while_first_is_open,
)
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_allowed_values_of_check,
    read_check_names,
    read_constraint_definition,
    read_index_definitions,
    read_model_check_names,
    read_row_level_security,
    read_trigger_definitions,
)

pytestmark = [allure.feature("replies")]

TABLE_STORY = "DATA_MODEL §3.6"
TABLE_NAME = "letter_chat_messages"
SEQUENCE_NAME = "letter_chat_messages_message_sequence_seq"
OPEN_ANSWER_INDEX_NAME = "uq_letter_chat_messages_open_answer"

# The migration just before `add_letter_chat_messages_table`.
PREVIOUS_MIGRATION_REVISION_ID = "c4a81f6e2d97"

ONE_SOURCE = [{"title": "Invented title", "url": "https://example.test/source"}]

OPEN_STATUSES = ("queued", "processing")
UNREADY_STATUSES = (*OPEN_STATUSES, "failed")

# How the later task for the chat answers describes this table.
CHAT_WORK_KIND = BackgroundWorkKind(
    name="chat_answer",
    id_column=LetterChatMessage.id,
    status_column=LetterChatMessage.processing_status,
    start_count_column=LetterChatMessage.work_start_count,
    updated_at_column=LetterChatMessage.updated_at,
    error_code_column=LetterChatMessage.error_code,
    error_codes=frozenset(ChatMessageErrorCode),
)


async def _add_message(
    session: AsyncSession,
    sender_role: str = ChatSenderRole.USER,
    processing_status: str = ChatMessageStatus.READY,
    **column_values: object,
) -> LetterChatMessage:
    letter = await add_new_letter(session)
    message = build_chat_message(
        letter.id, sender_role, processing_status, **column_values
    )
    await add_and_flush(session, message)
    return message


async def test_chat_message_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    message = await _add_message(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(message.id, UUID)
    assert message.message_sequence >= 1
    assert message.work_start_count == 0
    assert message.created_at == current_time
    assert message.updated_at == current_time


@pytest.mark.parametrize(
    "missing_column_name",
    [
        "letter_id",
        "sender_role",
        "chat_kind",
        "processing_status",
        "preview_was_updated",
        "source_references",
    ],
)
async def test_insert_chat_message_fails_when_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    letter = await add_new_letter(test_database_session)
    column_values = build_chat_message_column_values(letter.id)
    del column_values[missing_column_name]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(Base.metadata.tables[TABLE_NAME]).values(column_values)
        )


@pytest.mark.parametrize("processing_status", list(ChatMessageStatus))
@pytest.mark.parametrize("chat_kind", list(ChatKind))
async def test_answer_accepts_every_status_in_both_chats(
    test_database_session: AsyncSession,
    chat_kind: ChatKind,
    processing_status: ChatMessageStatus,
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Act
    message = await _add_message(
        test_database_session, "assistant", processing_status, chat_kind=chat_kind
    )

    # Assert
    await test_database_session.refresh(message)
    is_ready = processing_status == ChatMessageStatus.READY
    assert message.processing_status == processing_status
    assert message.chat_kind == chat_kind
    assert (message.message_text_encrypted is not None) is is_ready


@pytest.mark.parametrize("error_code", list(ChatMessageErrorCode))
async def test_failed_answer_accepts_every_error_code(
    test_database_session: AsyncSession, error_code: ChatMessageErrorCode
) -> None:
    allure.dynamic.story("API_DESIGN §3.4")

    # Act
    message = await _add_message(
        test_database_session, "assistant", "failed", error_code=error_code
    )

    # Assert
    assert message.error_code == error_code


@pytest.mark.parametrize(
    ("answer_basis", "source_references"),
    [
        ("official_sources", ONE_SOURCE),
        ("both", ONE_SOURCE),
        ("letter", []),
        ("not_found", []),
    ],
)
async def test_ready_answer_accepts_every_basis(
    test_database_session: AsyncSession,
    answer_basis: str,
    source_references: list[dict[str, str]],
) -> None:
    allure.dynamic.story("PRD R-02")

    # Act: only an answer of the reply chat can have changed the preview.
    message = await _add_message(
        test_database_session,
        "assistant",
        answer_basis=answer_basis,
        source_references=source_references,
        preview_was_updated=True,
    )

    # Assert
    await test_database_session.refresh(message)
    assert message.answer_basis == answer_basis
    assert message.source_references == source_references
    assert message.preview_was_updated is True


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [
        ("sender_role", ChatSenderRole),
        ("chat_kind", ChatKind),
        ("processing_status", ChatMessageStatus),
        ("answer_basis", ChatAnswerBasis),
        ("error_code", ChatMessageErrorCode),
    ],
    ids=["sender_role", "chat_kind", "status", "answer_basis", "error_code"],
)
async def test_allowed_values_of_messages_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_letter_chat_messages_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


@pytest.mark.parametrize(
    ("sender_role", "processing_status", "changed_values", "check_name"),
    [
        ("system", "ready", {}, "sender_role_allowed_values"),
        ("user", "ready", {"chat_kind": "other"}, "chat_kind_allowed_values"),
        ("assistant", "done", {}, "processing_status_allowed_values"),
        (
            "assistant",
            "ready",
            {"answer_basis": "guess"},
            "answer_basis_allowed_values",
        ),
        (
            "assistant",
            "failed",
            {"error_code": "pdf_rendering_failed"},
            "error_code_allowed_values",
        ),
        (
            "assistant",
            "failed",
            {"error_code": None},
            "error_code_set_exactly_when_failed",
        ),
        *(
            (
                sender_role,
                processing_status,
                {"error_code": "internal_error"},
                "error_code_set_exactly_when_failed",
            )
            for sender_role, processing_status in (
                ("user", "ready"),
                ("assistant", "queued"),
                ("assistant", "processing"),
                ("assistant", "ready"),
            )
        ),
        *(
            ("user", processing_status, {}, "user_message_is_ready")
            for processing_status in UNREADY_STATUSES
        ),
        ("user", "ready", {"work_start_count": 1}, "user_message_has_no_work_start"),
        *(
            (
                sender_role,
                "ready",
                {"message_text_encrypted": None},
                "text_set_exactly_when_ready",
            )
            for sender_role in ("user", "assistant")
        ),
        *(
            (
                "assistant",
                processing_status,
                {"message_text_encrypted": INVENTED_ENCRYPTED_VALUE},
                "text_set_exactly_when_ready",
            )
            for processing_status in UNREADY_STATUSES
        ),
        (
            "assistant",
            "ready",
            {"answer_basis": None},
            "answer_basis_exactly_in_ready_answer",
        ),
        *(
            (
                sender_role,
                processing_status,
                {"answer_basis": "letter"},
                "answer_basis_exactly_in_ready_answer",
            )
            for sender_role, processing_status in (
                ("user", "ready"),
                ("assistant", "queued"),
                ("assistant", "processing"),
                ("assistant", "failed"),
            )
        ),
        *(
            (
                sender_role,
                processing_status,
                {"preview_was_updated": True, "chat_kind": chat_kind},
                "preview_update_only_in_reply_answer",
            )
            for sender_role, processing_status, chat_kind in (
                ("user", "ready", "reply"),
                ("assistant", "queued", "reply"),
                ("assistant", "processing", "reply"),
                ("assistant", "failed", "reply"),
                ("assistant", "ready", "explanation"),
            )
        ),
        # `None` becomes the JSON value `null` here, not an SQL NULL.
        *(
            (
                "assistant",
                "ready",
                {"source_references": no_list},
                "source_references_is_array",
            )
            for no_list in ({}, {"title": "Invented title"}, "text", 1, None)
        ),
        *(
            (
                sender_role,
                processing_status,
                {"source_references": ONE_SOURCE},
                "sources_only_in_ready_answer",
            )
            for sender_role, processing_status in (
                ("user", "ready"),
                ("assistant", "queued"),
                ("assistant", "processing"),
                ("assistant", "failed"),
            )
        ),
        *(
            (
                "assistant",
                "ready",
                {"answer_basis": answer_basis, "source_references": []},
                "official_basis_has_a_source",
            )
            for answer_basis in ("official_sources", "both")
        ),
    ],
)
async def test_chat_message_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    sender_role: str,
    processing_status: str,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_letter_chat_messages_{check_name}"'):
        await _add_message(
            test_database_session, sender_role, processing_status, **changed_values
        )


@pytest.mark.parametrize("ids_come_from", ["database", "application"])
async def test_messages_of_one_flush_keep_their_order(
    test_database_session: AsyncSession, ids_come_from: str
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange: many questions, each with its waiting answer in another letter,
    # because a chat has only one open answer.
    session = test_database_session
    expected_pairs: list[tuple[UUID, str]] = []
    messages: list[LetterChatMessage] = []
    for _ in range(20):
        letter_id = (await add_new_letter(session)).id
        for sender_role, processing_status in (
            ("user", "ready"),
            ("assistant", "queued"),
        ):
            own_id = {"id": uuid4()} if ids_come_from == "application" else {}
            messages.append(
                build_chat_message(letter_id, sender_role, processing_status, **own_id)
            )
            expected_pairs.append((letter_id, sender_role))

    # Act
    session.add_all(messages)
    await session.flush()

    # Assert: `created_at` is equal everywhere and gives no order.
    rows = await session.execute(
        select(LetterChatMessage.letter_id, LetterChatMessage.sender_role).order_by(
            LetterChatMessage.message_sequence
        )
    )
    saved_pairs = [(letter_id, sender_role) for letter_id, sender_role in rows]
    creation_times = await session.scalars(
        select(LetterChatMessage.created_at).distinct()
    )
    assert saved_pairs == expected_pairs
    assert len(creation_times.all()) == 1


async def test_insert_with_an_own_message_sequence_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act and assert: only the database makes this number.
    with pytest.raises(DBAPIError, match='non-DEFAULT value into column "message_seq'):
        await _add_message(test_database_session, message_sequence=1)


async def test_update_of_the_message_sequence_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    message = await _add_message(test_database_session)

    # Act and assert
    with pytest.raises(DBAPIError, match='"message_sequence" can only be updated to'):
        await test_database_session.execute(
            update(LetterChatMessage)
            .where(LetterChatMessage.id == message.id)
            .values(message_sequence=1_000)
        )


@pytest.mark.parametrize("second_status", OPEN_STATUSES)
@pytest.mark.parametrize("first_status", OPEN_STATUSES)
async def test_second_open_answer_of_a_chat_is_rejected(
    test_database_session: AsyncSession, first_status: str, second_status: str
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    first = await _add_message(test_database_session, "assistant", first_status)

    # Act and assert
    with pytest.raises(IntegrityError, match=OPEN_ANSWER_INDEX_NAME):
        await add_and_flush(
            test_database_session,
            build_chat_message(first.letter_id, "assistant", second_status),
        )


async def test_open_answer_blocks_nothing_else(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    session = test_database_session
    open_answer = await _add_message(session, "assistant", "queued")
    letter_id = open_answer.letter_id

    # Act: finished answers, a question, the other chat and another letter.
    for message in (
        build_chat_message(letter_id, "assistant", "ready"),
        build_chat_message(letter_id, "assistant", "ready"),
        build_chat_message(letter_id, "assistant", "failed"),
        build_chat_message(letter_id, "assistant", "failed"),
        build_chat_message(letter_id, "user"),
        build_chat_message(letter_id, "assistant", "queued", chat_kind="explanation"),
    ):
        await add_and_flush(session, message)
    await _add_message(session, "assistant", "queued")

    # Assert
    assert await count_rows(session, LetterChatMessage) == 8


async def test_failed_answer_cannot_start_again_beside_an_open_one(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    session = test_database_session
    failed_answer = await _add_message(session, "assistant", "failed")
    await add_and_flush(
        session, build_chat_message(failed_answer.letter_id, "assistant", "queued")
    )

    # Act and assert: the index also counts for an UPDATE.
    with pytest.raises(IntegrityError, match=OPEN_ANSWER_INDEX_NAME):
        await session.execute(
            update(LetterChatMessage)
            .where(LetterChatMessage.id == failed_answer.id)
            .values(processing_status="queued", error_code=None)
        )


async def _save_open_answer(session: AsyncSession, letter_id: UUID) -> bool:
    # Give whether the answer was saved. Another error than the one of the
    # index fails the test.
    try:
        await add_and_flush(
            session, build_chat_message(letter_id, "assistant", "queued")
        )
    except IntegrityError as error:
        if OPEN_ANSWER_INDEX_NAME not in str(error.orig):
            raise
        return False
    return True


@pytest.mark.parametrize("first_commits", [True, False], ids=["commit", "rollback"])
async def test_two_sessions_never_open_two_answers_in_one_chat(
    test_database_session: AsyncSession, engine: AsyncEngine, first_commits: bool
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    letter_id = (await add_new_letter(test_database_session)).id
    await test_database_session.commit()
    create_session = create_session_factory(engine)

    # Act: the first answer is saved, but not committed.
    async with (
        asyncio.timeout(MAXIMUM_WAIT_SECONDS),
        create_session() as first_session,
        create_session() as second_session,
    ):
        first_is_saved = await _save_open_answer(first_session, letter_id)
        second_is_saved, second_has_waited = await run_second_while_first_is_open(
            engine,
            first_session,
            _save_open_answer(second_session, letter_id),
            first_commits=first_commits,
        )
        if second_is_saved:
            await second_session.commit()

    # Assert: the second one is saved only when the first one is undone.
    assert (first_is_saved, second_is_saved) == (True, not first_commits)
    assert second_has_waited is True
    assert await count_rows(test_database_session, LetterChatMessage) == 1


async def test_insert_chat_message_fails_when_letter_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert
    with pytest.raises(
        IntegrityError, match="fk_letter_chat_messages_letter_id_letters"
    ):
        await add_and_flush(test_database_session, build_chat_message(uuid4()))


async def test_delete_letter_deletes_only_its_own_chat_messages(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("H-04")

    # Arrange
    deleted_message = await _add_message(test_database_session)
    kept_message = await _add_message(test_database_session)

    # Act
    await test_database_session.execute(
        delete(Letter).where(Letter.id == deleted_message.letter_id)
    )

    # Assert
    message_ids = await test_database_session.scalars(select(LetterChatMessage.id))
    assert message_ids.all() == [kept_message.id]


async def _save_answer_with_status(session: AsyncSession, message_id: UUID) -> None:
    # What the later service function must do: everything in one UPDATE.
    await session.execute(
        update(LetterChatMessage)
        .where(LetterChatMessage.id == message_id)
        .values(
            message_text_encrypted=INVENTED_ENCRYPTED_VALUE,
            answer_basis=ChatAnswerBasis.BOTH,
            source_references=ONE_SOURCE,
            preview_was_updated=True,
            processing_status=ChatMessageStatus.READY,
        )
        .execution_options(synchronize_session=False)
    )


async def test_background_work_makes_a_chat_answer_ready(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Arrange
    session = test_database_session
    message = await _add_message(session, "assistant", "queued")

    # Act
    await claim_background_work(session, CHAT_WORK_KIND, message.id)
    await do_background_work(
        session, CHAT_WORK_KIND, message.id, _save_answer_with_status
    )

    # Assert: the shared code accepts a status that the service has set.
    await session.refresh(message)
    assert message.processing_status == ChatMessageStatus.READY
    assert message.work_start_count == 1
    assert message.message_text_encrypted == INVENTED_ENCRYPTED_VALUE
    assert message.source_references == ONE_SOURCE


async def test_foreign_key_of_chat_messages_uses_cascade(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, "fk_letter_chat_messages_letter_id_letters"
    )

    # Assert
    assert foreign_key_definition == (
        "FOREIGN KEY (letter_id) REFERENCES letters(id) ON DELETE CASCADE"
    )


async def test_chat_messages_table_has_only_the_updated_at_trigger(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, TABLE_NAME
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER set_updated_at_on_letter_chat_messages "
        "BEFORE UPDATE ON public.letter_chat_messages "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_chat_messages_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(test_database_session, TABLE_NAME)

    # Assert
    assert index_definitions == [
        "CREATE INDEX ix_letter_chat_messages_letter_id_message_sequence "
        "ON public.letter_chat_messages USING btree (letter_id, message_sequence)",
        "CREATE UNIQUE INDEX pk_letter_chat_messages "
        "ON public.letter_chat_messages USING btree (id)",
        "CREATE UNIQUE INDEX uq_letter_chat_messages_message_sequence "
        "ON public.letter_chat_messages USING btree (message_sequence)",
        "CREATE UNIQUE INDEX uq_letter_chat_messages_open_answer "
        "ON public.letter_chat_messages USING btree (letter_id, chat_kind) "
        "WHERE (processing_status = ANY (ARRAY['queued'::text, 'processing'::text]))",
    ]


async def test_chat_messages_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, TABLE_NAME
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_chat_messages_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(test_database_session, TABLE_NAME)

    # Assert
    assert len(database_check_names) == 14
    assert database_check_names == read_model_check_names(TABLE_NAME)


def test_upgrade_revokes_chat_rights_when_default_rights_are_open(
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Arrange: without open default rights, this test would pass even if the
    # migration revoked nothing (MEMORY D-205).
    with open_default_rights_at_revision(
        migrated_test_database_url, PREVIOUS_MIGRATION_REVISION_ID
    ) as alembic_configuration:
        # Act
        command.upgrade(alembic_configuration, "head")

        # Assert: the table, and the sequence that Postgres made for it.
        table_rights = asyncio.run(
            read_table_rights(migrated_test_database_url, f"public.{TABLE_NAME}")
        )
        sequence_rights = asyncio.run(
            read_sequence_rights(migrated_test_database_url, f"public.{SEQUENCE_NAME}")
        )
        no_rights = dict.fromkeys(DATA_API_ROLE_NAMES, False)
        assert table_rights == no_rights
        assert sequence_rights == no_rights
