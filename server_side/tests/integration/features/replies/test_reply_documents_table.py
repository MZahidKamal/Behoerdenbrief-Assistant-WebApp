"""Integration tests: the table `reply_documents` (T-247) on the TestDB.

Most tests write rows through the model `ReplyDocument` with a real session, so
the model and the migration are checked together. A refused row must name its
own constraint, so a test can never pass because of another error.

The two triggers have their own file, `test_reply_document_triggers.py`.
"""

import asyncio
from datetime import UTC, datetime
from enum import StrEnum
from typing import cast
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core.background_work import (
    BackgroundWorkKind,
    claim_background_work,
    do_background_work,
    mark_background_work_failed,
)
from app.core.database import Base, create_session_factory
from app.features.replies.constants import (
    DeliveryMethod,
    DocumentStatus,
    EmailDeliveryStatus,
    GenerationStatus,
    ReplyDocumentErrorCode,
)
from app.features.replies.models import ReplyDocument
from tests.factories.letters import INVENTED_ENCRYPTED_VALUE
from tests.factories.replies import (
    INVENTED_LOCKED_AT,
    INVENTED_SENT_ON,
    build_reply_document,
    build_reply_document_column_values,
)
from tests.support.database_rows import add_and_flush, add_new_letter, count_rows
from tests.support.default_rights import (
    DATA_API_ROLE_NAMES,
    read_function_rights,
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
TABLE_NAME = "reply_documents"
DRAFT_INDEX_NAME = "uq_reply_documents_draft"
VERSION_CONSTRAINT_NAME = "uq_reply_documents_letter_id_version_number"

# The migration just before `add_reply_documents_table`.
PREVIOUS_MIGRATION_REVISION_ID = "5e0d9b73a1c8"

EMAILED_AT = datetime(2026, 11, 3, 10, 5, tzinfo=UTC)
OLD_CONTENT: dict[str, object] = {
    "german_text_encrypted": INVENTED_ENCRYPTED_VALUE,
    "pdf_storage_path": "invented-user/invented-letter/old-file",
}
VERSION_STATUSES = ("locked", "sent")
UNREADY_STATUSES = ("queued", "processing", "failed")

# How the later tasks for the letter and for the email describe this table.
GENERATION_WORK_KIND = BackgroundWorkKind(
    name="reply_document",
    id_column=ReplyDocument.id,
    status_column=ReplyDocument.generation_status,
    start_count_column=ReplyDocument.work_start_count,
    updated_at_column=ReplyDocument.updated_at,
    error_code_column=ReplyDocument.error_code,
    error_codes=frozenset(ReplyDocumentErrorCode),
)
EMAIL_WORK_KIND = BackgroundWorkKind(
    name="reply_document_email",
    id_column=ReplyDocument.id,
    # The column is empty before the first email.
    status_column=cast(InstrumentedAttribute[str], ReplyDocument.email_delivery_status),
    start_count_column=ReplyDocument.email_delivery_start_count,
    updated_at_column=ReplyDocument.updated_at,
    running_status="queued",
    done_status="sent",
)


async def _add_document(
    session: AsyncSession,
    document_status: str = DocumentStatus.DRAFT,
    generation_status: str = GenerationStatus.READY,
    **column_values: object,
) -> ReplyDocument:
    letter = await add_new_letter(session)
    document = build_reply_document(
        letter.id, document_status, generation_status, **column_values
    )
    await add_and_flush(session, document)
    return document


async def test_reply_document_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    document = await _add_document(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(document.id, UUID)
    assert document.work_start_count == 0
    assert document.email_delivery_start_count == 0
    assert document.created_at == current_time
    assert document.updated_at == current_time


@pytest.mark.parametrize(
    "missing_column_name",
    [
        "letter_id",
        "document_status",
        "generation_status",
        "generation_requested_at",
    ],
)
async def test_insert_reply_document_fails_when_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    letter = await add_new_letter(test_database_session)
    column_values = build_reply_document_column_values(letter.id)
    del column_values[missing_column_name]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(Base.metadata.tables[TABLE_NAME]).values(column_values)
        )


@pytest.mark.parametrize(
    ("document_status", "generation_status", "changed_values"),
    [
        *(("draft", generation_status, {}) for generation_status in GenerationStatus),
        # A new generation runs or has failed. The old text and PDF stay.
        *(
            ("draft", generation_status, OLD_CONTENT)
            for generation_status in UNREADY_STATUSES
        ),
        *(
            ("draft", "failed", {"error_code": error_code})
            for error_code in ReplyDocumentErrorCode
        ),
        ("locked", "ready", {}),
        ("sent", "ready", {}),
        ("locked", "ready", {"version_number": 7}),
        *(
            (
                "locked",
                "ready",
                {
                    "delivery_method": "email",
                    "email_delivery_status": email_status,
                    "emailed_at": emailed_at,
                    "email_delivery_start_count": 2,
                    "downloaded_at": None,
                },
            )
            for email_status, emailed_at in (
                ("queued", None),
                ("failed", None),
                ("sent", EMAILED_AT),
                # "Send again" after a good email.
                ("queued", EMAILED_AT),
                ("failed", EMAILED_AT),
            )
        ),
        # Locked by a download, and later also sent by email.
        ("locked", "ready", {"email_delivery_status": "queued"}),
    ],
)
async def test_every_allowed_document_can_be_saved(
    test_database_session: AsyncSession,
    document_status: str,
    generation_status: str,
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    document = await _add_document(
        test_database_session, document_status, generation_status, **changed_values
    )

    # Assert
    await test_database_session.refresh(document)
    assert document.document_status == document_status
    assert document.generation_status == generation_status
    for column_name, value in changed_values.items():
        assert getattr(document, column_name) == value


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [
        ("document_status", DocumentStatus),
        ("generation_status", GenerationStatus),
        ("error_code", ReplyDocumentErrorCode),
        ("delivery_method", DeliveryMethod),
        ("email_delivery_status", EmailDeliveryStatus),
    ],
    ids=["status", "generation", "error_code", "delivery_method", "email_status"],
)
async def test_allowed_values_of_documents_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_reply_documents_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


@pytest.mark.parametrize(
    ("document_status", "generation_status", "changed_values", "check_name"),
    [
        ("gone", "ready", {}, "document_status_allowed_values"),
        ("draft", "done", {}, "generation_status_allowed_values"),
        ("draft", "failed", {"error_code": "other"}, "error_code_allowed_values"),
        (
            "locked",
            "ready",
            {"delivery_method": "letter"},
            "delivery_method_allowed_values",
        ),
        (
            "locked",
            "ready",
            {"email_delivery_status": "processing"},
            "email_delivery_status_allowed_values",
        ),
        (
            "draft",
            "failed",
            {"error_code": None},
            "error_code_set_exactly_when_failed",
        ),
        *(
            (
                "draft",
                generation_status,
                {"error_code": "internal_error"},
                "error_code_set_exactly_when_failed",
            )
            for generation_status in ("queued", "processing", "ready")
        ),
        *(
            (
                "draft",
                generation_status,
                {column_name: OLD_CONTENT[column_name]},
                "text_and_pdf_set_together",
            )
            for generation_status in UNREADY_STATUSES
            for column_name in OLD_CONTENT
        ),
        *(
            (
                "draft",
                "ready",
                dict.fromkeys(column_names),
                "ready_document_has_text_and_pdf",
            )
            for column_names in (
                ["german_text_encrypted"],
                ["pdf_storage_path"],
                ["german_text_encrypted", "pdf_storage_path"],
            )
        ),
        ("draft", "ready", {"pdf_storage_path": ""}, "pdf_storage_path_not_empty"),
        *(
            (
                document_status,
                generation_status,
                OLD_CONTENT,
                "locked_document_is_ready",
            )
            for document_status in VERSION_STATUSES
            for generation_status in UNREADY_STATUSES
        ),
        (
            "draft",
            "ready",
            {"version_number": 1},
            "version_number_exactly_when_locked",
        ),
        (
            "draft",
            "ready",
            {"delivery_method": "download"},
            "delivery_method_exactly_when_locked",
        ),
        (
            "draft",
            "ready",
            {"locked_at": INVENTED_LOCKED_AT},
            "locked_at_exactly_when_locked",
        ),
        *(
            (
                document_status,
                "ready",
                {column_name: None},
                f"{column_name}_exactly_when_locked",
            )
            for document_status in VERSION_STATUSES
            for column_name in ("version_number", "delivery_method", "locked_at")
        ),
        *(
            (
                "locked",
                "ready",
                {"version_number": version_number},
                "version_number_from_one",
            )
            for version_number in (0, -1)
        ),
        *(
            ("draft", "ready", {column_name: value}, "draft_has_no_delivery")
            for column_name, value in (
                ("downloaded_at", EMAILED_AT),
                ("emailed_at", EMAILED_AT),
                ("email_delivery_status", "queued"),
                ("email_delivery_start_count", 1),
            )
        ),
        *(
            (
                document_status,
                "ready",
                {"sent_on": INVENTED_SENT_ON},
                "sent_on_exactly_when_sent",
            )
            for document_status in ("draft", "locked")
        ),
        ("sent", "ready", {"sent_on": None}, "sent_on_exactly_when_sent"),
        (
            "locked",
            "ready",
            {"delivery_method": "email"},
            "email_delivery_has_a_status",
        ),
        (
            "locked",
            "ready",
            {"email_delivery_status": "sent"},
            "sent_email_has_a_time",
        ),
    ],
)
async def test_reply_document_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    document_status: str,
    generation_status: str,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_reply_documents_{check_name}"'):
        await _add_document(
            test_database_session,
            document_status,
            generation_status,
            **changed_values,
        )


async def test_second_draft_of_a_letter_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD R-05")

    # Arrange
    draft = await _add_document(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match=DRAFT_INDEX_NAME):
        await add_and_flush(
            test_database_session,
            build_reply_document(draft.letter_id, "draft", "queued"),
        )


async def test_same_version_number_twice_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD R-08")

    # Arrange
    version = await _add_document(test_database_session, "sent")

    # Act and assert
    with pytest.raises(IntegrityError, match=VERSION_CONSTRAINT_NAME):
        await add_and_flush(
            test_database_session, build_reply_document(version.letter_id, "locked")
        )


async def test_letter_can_have_many_versions_and_one_draft(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD R-08")

    # Arrange
    session = test_database_session
    first_version = await _add_document(session, "sent")
    letter_id = first_version.letter_id

    # Act: more versions and a draft, and the same number in another letter.
    for document in (
        build_reply_document(letter_id, "locked", version_number=2),
        build_reply_document(letter_id, "locked", version_number=3),
        build_reply_document(letter_id),
    ):
        await add_and_flush(session, document)
    await _add_document(session, "locked")

    # Assert
    assert await count_rows(session, ReplyDocument) == 5


async def test_same_pdf_path_twice_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    first = await _add_document(test_database_session)

    # Act and assert: also for another letter.
    with pytest.raises(IntegrityError, match="uq_reply_documents_pdf_storage_path"):
        await _add_document(
            test_database_session, pdf_storage_path=first.pdf_storage_path
        )


async def test_insert_reply_document_fails_when_letter_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_reply_documents_letter_id_letters"):
        await add_and_flush(test_database_session, build_reply_document(uuid4()))


async def _save_document(
    session: AsyncSession, document: ReplyDocument, constraint_name: str
) -> bool:
    # Give whether the document was saved. Another error than the expected one
    # fails the test.
    try:
        await add_and_flush(session, document)
    except IntegrityError as error:
        if constraint_name not in str(error.orig):
            raise
        return False
    return True


@pytest.mark.parametrize("first_commits", [True, False], ids=["commit", "rollback"])
@pytest.mark.parametrize(
    ("document_status", "constraint_name"),
    [("draft", DRAFT_INDEX_NAME), ("locked", VERSION_CONSTRAINT_NAME)],
    ids=["two_drafts", "same_version_number"],
)
async def test_two_sessions_never_save_the_same_document_twice(
    test_database_session: AsyncSession,
    engine: AsyncEngine,
    document_status: str,
    constraint_name: str,
    first_commits: bool,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    letter_id = (await add_new_letter(test_database_session)).id
    await test_database_session.commit()
    create_session = create_session_factory(engine)

    # Act: the first document is saved, but not committed.
    async with (
        asyncio.timeout(MAXIMUM_WAIT_SECONDS),
        create_session() as first_session,
        create_session() as second_session,
    ):
        first_is_saved = await _save_document(
            first_session,
            build_reply_document(letter_id, document_status),
            constraint_name,
        )
        second_is_saved, second_has_waited = await run_second_while_first_is_open(
            engine,
            first_session,
            _save_document(
                second_session,
                build_reply_document(letter_id, document_status),
                constraint_name,
            ),
            first_commits=first_commits,
        )
        if second_is_saved:
            await second_session.commit()

    # Assert: the second one is saved only when the first one is undone.
    assert (first_is_saved, second_is_saved) == (True, not first_commits)
    assert second_has_waited is True
    assert await count_rows(test_database_session, ReplyDocument) == 1


async def _save_new_content(session: AsyncSession, document_id: UUID) -> None:
    # A draft may have its content before the shared code sets `ready`.
    await session.execute(
        update(ReplyDocument)
        .where(ReplyDocument.id == document_id)
        .values(OLD_CONTENT)
        .execution_options(synchronize_session=False)
    )


async def test_background_work_makes_a_draft_ready(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Arrange
    session = test_database_session
    draft = await _add_document(session, "draft", "queued")

    # Act
    await claim_background_work(session, GENERATION_WORK_KIND, draft.id)
    await do_background_work(session, GENERATION_WORK_KIND, draft.id, _save_new_content)

    # Assert
    await session.refresh(draft)
    assert draft.generation_status == GenerationStatus.READY
    assert draft.work_start_count == 1
    assert draft.pdf_storage_path == OLD_CONTENT["pdf_storage_path"]


@pytest.mark.parametrize("error_code", list(ReplyDocumentErrorCode))
async def test_failed_generation_keeps_the_old_content_of_the_draft(
    test_database_session: AsyncSession, error_code: ReplyDocumentErrorCode
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Arrange
    session = test_database_session
    draft = await _add_document(session, "draft", "processing", **OLD_CONTENT)

    # Act
    await mark_background_work_failed(
        session, GENERATION_WORK_KIND, draft.id, error_code
    )

    # Assert
    await session.refresh(draft)
    assert draft.generation_status == GenerationStatus.FAILED
    assert draft.error_code == error_code
    assert draft.pdf_storage_path == OLD_CONTENT["pdf_storage_path"]


async def _save_email_time(session: AsyncSession, document_id: UUID) -> None:
    await session.execute(
        update(ReplyDocument)
        .where(ReplyDocument.id == document_id)
        .values(emailed_at=EMAILED_AT)
        .execution_options(synchronize_session=False)
    )


async def _forget_email_time(session: AsyncSession, document_id: UUID) -> None:
    # A service function that sends the email, but does not save the time.
    del session, document_id


async def _add_waiting_email(session: AsyncSession) -> ReplyDocument:
    return await _add_document(
        session,
        "locked",
        delivery_method="email",
        email_delivery_status="queued",
        downloaded_at=None,
    )


async def test_email_work_can_run_on_a_locked_version(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD R-07")

    # Arrange
    session = test_database_session
    version = await _add_waiting_email(session)

    # Act: the triggers must allow every step of the shared code.
    await claim_background_work(session, EMAIL_WORK_KIND, version.id)
    await do_background_work(session, EMAIL_WORK_KIND, version.id, _save_email_time)

    # Assert
    await session.refresh(version)
    assert version.email_delivery_status == EmailDeliveryStatus.SENT
    assert version.email_delivery_start_count == 1
    assert version.emailed_at == EMAILED_AT
    assert version.work_start_count == 0


async def test_email_work_cannot_end_well_without_its_time(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD R-07")

    # Arrange
    session = test_database_session
    version = await _add_waiting_email(session)
    await claim_background_work(session, EMAIL_WORK_KIND, version.id)

    # Act and assert
    with pytest.raises(IntegrityError, match="sent_email_has_a_time"):
        await do_background_work(
            session, EMAIL_WORK_KIND, version.id, _forget_email_time
        )


async def test_email_work_of_a_locked_version_can_fail(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD R-07")

    # Arrange
    session = test_database_session
    version = await _add_waiting_email(session)

    # Act
    await mark_background_work_failed(
        session, EMAIL_WORK_KIND, version.id, "internal_error"
    )

    # Assert: the generation has no error, only the email.
    await session.refresh(version)
    assert version.email_delivery_status == EmailDeliveryStatus.FAILED
    assert version.error_code is None


async def test_foreign_key_of_reply_documents_uses_cascade(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, "fk_reply_documents_letter_id_letters"
    )

    # Assert
    assert foreign_key_definition == (
        "FOREIGN KEY (letter_id) REFERENCES letters(id) ON DELETE CASCADE"
    )


async def test_reply_documents_table_has_its_three_triggers(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, TABLE_NAME
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_locked_document_change_on_reply_documents "
        "BEFORE UPDATE ON public.reply_documents "
        "FOR EACH ROW EXECUTE FUNCTION reject_locked_document_change()",
        "CREATE TRIGGER reject_locked_document_delete_on_reply_documents "
        "BEFORE DELETE ON public.reply_documents "
        "FOR EACH ROW EXECUTE FUNCTION reject_locked_document_delete()",
        "CREATE TRIGGER set_updated_at_on_reply_documents "
        "BEFORE UPDATE ON public.reply_documents "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_reply_documents_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(test_database_session, TABLE_NAME)

    # Assert
    assert index_definitions == [
        "CREATE UNIQUE INDEX pk_reply_documents "
        "ON public.reply_documents USING btree (id)",
        "CREATE UNIQUE INDEX uq_reply_documents_draft "
        "ON public.reply_documents USING btree (letter_id) "
        "WHERE (document_status = 'draft'::text)",
        "CREATE UNIQUE INDEX uq_reply_documents_letter_id_version_number "
        "ON public.reply_documents USING btree (letter_id, version_number)",
        "CREATE UNIQUE INDEX uq_reply_documents_pdf_storage_path "
        "ON public.reply_documents USING btree (pdf_storage_path)",
    ]


async def test_reply_documents_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, TABLE_NAME
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_reply_documents_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(test_database_session, TABLE_NAME)

    # Assert
    assert len(database_check_names) == 18
    assert database_check_names == read_model_check_names(TABLE_NAME)


def test_upgrade_revokes_document_rights_when_default_rights_are_open(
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

        # Assert: the table and both trigger functions.
        no_rights = dict.fromkeys(DATA_API_ROLE_NAMES, False)
        table_rights = asyncio.run(
            read_table_rights(migrated_test_database_url, f"public.{TABLE_NAME}")
        )
        assert table_rights == no_rights
        for function_signature in (
            "public.reject_locked_document_change()",
            "public.reject_locked_document_delete()",
        ):
            function_rights = asyncio.run(
                read_function_rights(migrated_test_database_url, function_signature)
            )
            assert function_rights == no_rights
