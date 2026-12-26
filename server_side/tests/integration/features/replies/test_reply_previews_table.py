"""Integration tests: the table `reply_previews` (T-245) on the TestDB.

Most tests write rows through the model `ReplyPreview` with a real session, so
the model and the migration are checked together. A refused row must name its
own constraint, so a test can never pass because of another error.

The migration test is a normal `def` function, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import (
    BackgroundWorkKind,
    claim_background_work,
    do_background_work,
    mark_background_work_failed,
)
from app.core.database import Base
from app.core.exceptions import CommonErrorCode
from app.features.letters.models import Letter
from app.features.replies.constants import GenerationStatus, ReplyPreviewErrorCode
from app.features.replies.models import ReplyPreview
from tests.factories.letters import INVENTED_ENCRYPTED_VALUE
from tests.factories.replies import (
    INVENTED_TEXT_CHANGED_AT,
    build_reply_preview,
    build_reply_preview_column_values,
)
from tests.support.database_rows import add_and_flush, add_new_letter
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import open_default_rights_at_revision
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
TABLE_NAME = "reply_previews"

# The migration just before `add_reply_previews_table`.
PREVIOUS_MIGRATION_REVISION_ID = "7b3e92d05ac4"

# How the later task `create_reply_preview` describes this table.
PREVIEW_WORK_KIND = BackgroundWorkKind(
    name="reply_preview",
    id_column=ReplyPreview.id,
    status_column=ReplyPreview.generation_status,
    start_count_column=ReplyPreview.work_start_count,
    updated_at_column=ReplyPreview.updated_at,
    error_code_column=ReplyPreview.error_code,
    error_codes=frozenset(ReplyPreviewErrorCode),
)


async def _add_preview(
    session: AsyncSession,
    generation_status: str = GenerationStatus.QUEUED,
    **column_values: object,
) -> ReplyPreview:
    letter = await add_new_letter(session)
    preview = build_reply_preview(letter.id, generation_status, **column_values)
    await add_and_flush(session, preview)
    return preview


async def test_preview_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    preview = await _add_preview(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(preview.id, UUID)
    assert preview.work_start_count == 0
    assert preview.created_at == current_time
    assert preview.updated_at == current_time


@pytest.mark.parametrize("missing_column_name", ["letter_id", "generation_status"])
async def test_insert_preview_fails_when_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    letter = await add_new_letter(test_database_session)
    column_values = build_reply_preview_column_values(letter.id)
    del column_values[missing_column_name]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(Base.metadata.tables[TABLE_NAME]).values(column_values)
        )


@pytest.mark.parametrize("generation_status", list(GenerationStatus))
async def test_preview_accepts_every_status(
    test_database_session: AsyncSession, generation_status: GenerationStatus
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Act
    preview = await _add_preview(test_database_session, generation_status)

    # Assert
    await test_database_session.refresh(preview)
    is_ready = generation_status == GenerationStatus.READY
    assert preview.generation_status == generation_status
    assert (preview.bengali_preview_encrypted is not None) is is_ready


@pytest.mark.parametrize("error_code", list(ReplyPreviewErrorCode))
async def test_failed_preview_accepts_every_error_code(
    test_database_session: AsyncSession, error_code: ReplyPreviewErrorCode
) -> None:
    allure.dynamic.story("API_DESIGN §3.4")

    # Act
    preview = await _add_preview(
        test_database_session, GenerationStatus.FAILED, error_code=error_code
    )

    # Assert
    assert preview.error_code == error_code


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [
        ("generation_status", GenerationStatus),
        ("error_code", ReplyPreviewErrorCode),
    ],
    ids=["status", "error_code"],
)
async def test_allowed_values_of_previews_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_reply_previews_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


def test_preview_error_codes_contain_the_code_of_the_background_work() -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Assert: the shared background work stores this code.
    assert ReplyPreviewErrorCode.INTERNAL_ERROR == str(CommonErrorCode.INTERNAL_ERROR)


@pytest.mark.parametrize(
    ("generation_status", "changed_values", "check_name"),
    [
        ("done", {}, "generation_status_allowed_values"),
        (
            "failed",
            {"error_code": "pdf_rendering_failed"},
            "error_code_allowed_values",
        ),
        ("failed", {"error_code": None}, "error_code_set_exactly_when_failed"),
        *(
            (
                generation_status,
                {"error_code": "internal_error"},
                "error_code_set_exactly_when_failed",
            )
            for generation_status in ("queued", "processing", "ready")
        ),
        # The time goes with the text, so only the rule about the text breaks.
        (
            "ready",
            {"bengali_preview_encrypted": None, "text_changed_at": None},
            "text_set_exactly_when_ready",
        ),
        *(
            (
                generation_status,
                {
                    "bengali_preview_encrypted": INVENTED_ENCRYPTED_VALUE,
                    "text_changed_at": INVENTED_TEXT_CHANGED_AT,
                },
                "text_set_exactly_when_ready",
            )
            for generation_status in ("queued", "processing", "failed")
        ),
        (
            "ready",
            {"open_questions_encrypted": None},
            "open_questions_set_exactly_when_ready",
        ),
        *(
            (
                generation_status,
                {"open_questions_encrypted": INVENTED_ENCRYPTED_VALUE},
                "open_questions_set_exactly_when_ready",
            )
            for generation_status in ("queued", "processing", "failed")
        ),
        ("ready", {"text_changed_at": None}, "text_changed_at_set_exactly_with_text"),
        (
            "queued",
            {"text_changed_at": INVENTED_TEXT_CHANGED_AT},
            "text_changed_at_set_exactly_with_text",
        ),
    ],
)
async def test_preview_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    generation_status: str,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_reply_previews_{check_name}"'):
        await _add_preview(test_database_session, generation_status, **changed_values)


async def test_second_preview_of_a_letter_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    preview = await _add_preview(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_reply_previews_letter_id"):
        await add_and_flush(
            test_database_session, build_reply_preview(preview.letter_id)
        )


async def test_insert_preview_fails_when_letter_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_reply_previews_letter_id_letters"):
        await add_and_flush(test_database_session, build_reply_preview(uuid4()))


async def test_delete_letter_deletes_only_its_own_preview(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("H-04")

    # Arrange
    deleted_preview = await _add_preview(test_database_session, GenerationStatus.READY)
    kept_preview = await _add_preview(test_database_session, GenerationStatus.READY)

    # Act
    await test_database_session.execute(
        delete(Letter).where(Letter.id == deleted_preview.letter_id)
    )

    # Assert
    preview_ids = await test_database_session.scalars(select(ReplyPreview.id))
    assert preview_ids.all() == [kept_preview.id]


async def test_new_key_changes_updated_at_and_not_the_time_of_the_text(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("SECURITY §5.3")

    # Arrange: old times, because `now()` stays the same in one transaction.
    old_time = datetime(2026, 1, 1, tzinfo=UTC)
    preview = await _add_preview(
        test_database_session, GenerationStatus.READY, updated_at=old_time
    )
    updated_at_before = preview.updated_at

    # Act: no trigger protects a preview, so a new key can always be written.
    new_value = b"\x02" + INVENTED_ENCRYPTED_VALUE[1:]
    preview.bengali_preview_encrypted = new_value
    preview.open_questions_encrypted = new_value
    await test_database_session.flush()

    # Assert: a draft would look outdated if `updated_at` decided it.
    current_time = await test_database_session.scalar(select(func.now()))
    await test_database_session.refresh(preview)
    assert preview.bengali_preview_encrypted == new_value
    assert updated_at_before == old_time
    assert preview.updated_at == current_time
    assert preview.text_changed_at == INVENTED_TEXT_CHANGED_AT


async def _save_result_with_status(session: AsyncSession, preview_id: UUID) -> None:
    # What the later service function must do: everything in one UPDATE.
    await session.execute(
        update(ReplyPreview)
        .where(ReplyPreview.id == preview_id)
        .values(
            bengali_preview_encrypted=INVENTED_ENCRYPTED_VALUE,
            open_questions_encrypted=INVENTED_ENCRYPTED_VALUE,
            text_changed_at=func.now(),
            generation_status=GenerationStatus.READY,
        )
        .execution_options(synchronize_session=False)
    )


async def _save_result_without_status(session: AsyncSession, preview_id: UUID) -> None:
    await session.execute(
        update(ReplyPreview)
        .where(ReplyPreview.id == preview_id)
        .values(
            bengali_preview_encrypted=INVENTED_ENCRYPTED_VALUE,
            open_questions_encrypted=INVENTED_ENCRYPTED_VALUE,
            text_changed_at=func.now(),
        )
        .execution_options(synchronize_session=False)
    )


async def _read_state(
    session: AsyncSession, preview_id: UUID
) -> tuple[str, str | None, int, bool]:
    # The shared functions write past the loaded object.
    result = await session.execute(
        select(
            ReplyPreview.generation_status,
            ReplyPreview.error_code,
            ReplyPreview.work_start_count,
            ReplyPreview.bengali_preview_encrypted.is_not(None),
        ).where(ReplyPreview.id == preview_id)
    )
    status, error_code, start_count, has_text = result.one()
    return status, error_code, start_count, has_text


async def test_background_work_makes_a_preview_ready(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Arrange
    session = test_database_session
    preview = await _add_preview(session)

    # Act
    await claim_background_work(session, PREVIEW_WORK_KIND, preview.id)
    claimed_state = await _read_state(session, preview.id)
    await do_background_work(
        session, PREVIEW_WORK_KIND, preview.id, _save_result_with_status
    )

    # Assert: the shared code accepts a status that the service has set.
    assert claimed_state == ("processing", None, 1, False)
    assert await _read_state(session, preview.id) == ("ready", None, 1, True)


async def test_background_work_cannot_save_a_text_before_the_status(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Arrange
    session = test_database_session
    preview = await _add_preview(session)
    await claim_background_work(session, PREVIEW_WORK_KIND, preview.id)

    # Act and assert: the shared code sets `ready` only after the service.
    # Two rules break, and Postgres names the first one of the alphabet.
    with pytest.raises(IntegrityError, match="set_exactly_when_ready"):
        await do_background_work(
            session, PREVIEW_WORK_KIND, preview.id, _save_result_without_status
        )


@pytest.mark.parametrize("error_code", list(ReplyPreviewErrorCode))
async def test_background_work_can_mark_a_preview_as_failed(
    test_database_session: AsyncSession, error_code: ReplyPreviewErrorCode
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Arrange
    session = test_database_session
    preview = await _add_preview(session, GenerationStatus.PROCESSING)

    # Act
    await mark_background_work_failed(
        session, PREVIEW_WORK_KIND, preview.id, error_code
    )

    # Assert
    state = await _read_state(session, preview.id)
    assert state == ("failed", error_code, 0, False)


async def test_foreign_key_of_previews_uses_cascade(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, "fk_reply_previews_letter_id_letters"
    )

    # Assert
    assert foreign_key_definition == (
        "FOREIGN KEY (letter_id) REFERENCES letters(id) ON DELETE CASCADE"
    )


async def test_previews_table_has_only_the_updated_at_trigger(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, TABLE_NAME
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER set_updated_at_on_reply_previews "
        "BEFORE UPDATE ON public.reply_previews "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_previews_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(test_database_session, TABLE_NAME)

    # Assert
    assert index_definitions == [
        "CREATE UNIQUE INDEX pk_reply_previews "
        "ON public.reply_previews USING btree (id)",
        "CREATE UNIQUE INDEX uq_reply_previews_letter_id "
        "ON public.reply_previews USING btree (letter_id)",
    ]


async def test_previews_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, TABLE_NAME
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_previews_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(test_database_session, TABLE_NAME)

    # Assert
    assert len(database_check_names) == 6
    assert database_check_names == read_model_check_names(TABLE_NAME)


def test_upgrade_revokes_previews_rights_when_default_rights_are_open(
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

        # Assert
        rights_by_role = asyncio.run(
            read_table_rights(migrated_test_database_url, f"public.{TABLE_NAME}")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)
