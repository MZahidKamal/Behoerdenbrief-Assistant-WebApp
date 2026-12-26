"""Integration tests: the table `letters` (T-212) on the TestDB.

Most tests write rows through the model `Letter` with a real session, so the
model and the migration are checked together. A refused row must name its own
constraint, so a test can never pass because of another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, date, datetime
from enum import StrEnum
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.database import Base, create_database_engine
from app.core.exceptions import CommonErrorCode
from app.features.authorities.models import Authority
from app.features.letters.constants import (
    AuthorityRecognitionConfidence,
    LetterErrorCode,
    LetterKind,
    LetterProcessingStatus,
    LetterProcessingStep,
)
from app.features.letters.models import Letter
from app.features.transactions.models import TokenUsage, Transaction
from app.features.users.models import User
from tests.factories.letters import (
    INVENTED_ENCRYPTED_VALUE,
    build_letter,
    build_letter_column_values,
)
from tests.factories.transactions import build_token_usage, build_transaction
from tests.factories.users import build_user
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_letter,
    add_new_user,
    count_rows,
    save_and_commit_rows,
)
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
    open_default_rights_at_revision,
    read_relation_exists,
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
from tests.support.worker_runtime import empty_test_database, use_own_connection

pytestmark = [allure.feature("letters")]

TABLE_STORY = "DATA_MODEL §3.5"

# The migration just before `add_letters_table`.
PREVIOUS_MIGRATION_REVISION_ID = "56a8dce98f12"

# The migration just before `add_upload_key_to_letters`.
REVISION_BEFORE_UPLOAD_KEY = "9600fe0359f9"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_LETTERS_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_letters_authority_id ON public.letters USING btree (authority_id)",
    "CREATE INDEX ix_letters_recognised_authority_id "
    "ON public.letters USING btree (recognised_authority_id)",
    "CREATE INDEX ix_letters_user_id_created_at "
    "ON public.letters USING btree (user_id, created_at)",
    "CREATE UNIQUE INDEX pk_letters ON public.letters USING btree (id)",
    "CREATE UNIQUE INDEX uq_letters_id_user_id "
    "ON public.letters USING btree (id, user_id)",
    "CREATE UNIQUE INDEX uq_letters_user_id_upload_key "
    "ON public.letters USING btree (user_id, upload_key) "
    "WHERE (upload_key IS NOT NULL)",
]

INVENTED_LETTER_DATE = date(2026, 1, 12)


async def _add_letter_with_authority(
    session: AsyncSession,
    letter_kind: str,
    processing_status: str,
    authority_columns: tuple[str, ...],
    **changed_values: object,
) -> Letter:
    # A parameter of a test cannot hold the id of a saved row. So it names the
    # columns that get the id of a new authority. The others stay empty.
    user = await add_new_user(session)
    authority = await add_new_authority(session)
    authority_values = dict.fromkeys(authority_columns, authority.id)
    letter = build_letter(
        user.id, letter_kind, processing_status, **authority_values, **changed_values
    )
    await add_and_flush(session, letter)
    return letter


async def test_letter_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    letter = await add_new_letter(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(letter.id, UUID)
    assert letter.work_start_count == 0
    assert letter.created_at == current_time
    assert letter.updated_at == current_time

    # Every other column that may be empty is empty.
    optional_values = {
        column.name: getattr(letter, column.name)
        for column in Letter.__table__.columns
        if column.nullable
    }
    assert len(optional_values) == 14
    assert set(optional_values.values()) == {None}


@pytest.mark.parametrize(
    "missing_column_name", ["user_id", "letter_kind", "processing_status"]
)
async def test_insert_letter_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    user = await add_new_user(test_database_session)
    column_values = build_letter_column_values(user.id)
    del column_values[missing_column_name]
    letters_table = Base.metadata.tables["letters"]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(insert(letters_table).values(column_values))


@pytest.mark.parametrize(
    ("letter_kind", "processing_status", "authority_columns", "changed_values"),
    [
        ("uploaded", "queued", (), {}),
        ("uploaded", "processing", (), {}),
        ("uploaded", "failed", (), {}),
        ("uploaded", "ready", ("authority_id",), {}),
        ("composed", "ready", ("authority_id",), {}),
        # The AI has recognised the authority.
        (
            "uploaded",
            "processing",
            ("authority_id", "recognised_authority_id"),
            {"authority_recognition_confidence": "high"},
        ),
        (
            "uploaded",
            "ready",
            ("authority_id", "recognised_authority_id"),
            {
                "authority_recognition_confidence": "low",
                "letter_date": INVENTED_LETTER_DATE,
                "extracted_deadline": date(2026, 2, 12),
                "user_deadline": date(2026, 2, 10),
                "reply_needed": True,
                "search_queries_encrypted": INVENTED_ENCRYPTED_VALUE,
            },
        ),
        # The AI found no authority, and the user chose one (PRD E-10).
        (
            "uploaded",
            "processing",
            ("authority_id",),
            {"authority_changed_by_user_at": datetime(2026, 1, 16, tzinfo=UTC)},
        ),
        # The shared background work does not clear the step.
        ("uploaded", "failed", (), {"processing_step": "reading"}),
        ("uploaded", "ready", ("authority_id",), {"processing_step": "analysing"}),
    ],
    ids=[
        "queued",
        "processing",
        "failed",
        "ready",
        "composed",
        "recognised",
        "ready_with_all_values",
        "authority_chosen_by_user",
        "failed_with_its_last_step",
        "ready_with_its_last_step",
    ],
)
async def test_letter_accepts_every_valid_state(
    test_database_session: AsyncSession,
    letter_kind: str,
    processing_status: str,
    authority_columns: tuple[str, ...],
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    await _add_letter_with_authority(
        test_database_session,
        letter_kind,
        processing_status,
        authority_columns,
        **changed_values,
    )

    # Assert
    assert await count_rows(test_database_session, Letter) == 1


@pytest.mark.parametrize("processing_step", list(LetterProcessingStep))
async def test_letter_accepts_every_processing_step(
    test_database_session: AsyncSession, processing_step: LetterProcessingStep
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.1")

    # Act
    letter = await add_new_letter(
        test_database_session,
        processing_status="processing",
        processing_step=processing_step,
    )

    # Assert
    assert letter.processing_step == processing_step


@pytest.mark.parametrize("error_code", list(LetterErrorCode))
async def test_failed_letter_accepts_every_error_code(
    test_database_session: AsyncSession, error_code: LetterErrorCode
) -> None:
    allure.dynamic.story("API_DESIGN §3.4")

    # Act
    letter = await add_new_letter(
        test_database_session, processing_status="failed", error_code=error_code
    )

    # Assert
    assert letter.error_code == error_code


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [
        ("letter_kind", LetterKind),
        ("processing_status", LetterProcessingStatus),
        ("processing_step", LetterProcessingStep),
        ("authority_recognition_confidence", AuthorityRecognitionConfidence),
        ("error_code", LetterErrorCode),
    ],
    ids=["kind", "status", "step", "confidence", "error_code"],
)
async def test_allowed_values_of_letters_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_letters_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


def test_error_codes_contain_the_code_of_the_background_work() -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Assert: the shared background work stores this code.
    assert LetterErrorCode.INTERNAL_ERROR == str(CommonErrorCode.INTERNAL_ERROR)


@pytest.mark.parametrize(
    (
        "letter_kind",
        "processing_status",
        "authority_columns",
        "changed_values",
        "check_name",
    ),
    [
        ("scanned", "queued", (), {}, "letter_kind_allowed_values"),
        ("uploaded", "done", (), {}, "processing_status_allowed_values"),
        (
            "uploaded",
            "processing",
            (),
            {"processing_step": "sending"},
            "processing_step_allowed_values",
        ),
        (
            "uploaded",
            "processing",
            ("authority_id", "recognised_authority_id"),
            {"authority_recognition_confidence": "medium"},
            "authority_recognition_confidence_allowed_values",
        ),
        (
            "uploaded",
            "failed",
            (),
            {"error_code": "pdf_rendering_failed"},
            "error_code_allowed_values",
        ),
        (
            "uploaded",
            "failed",
            (),
            {"error_code": None},
            "error_code_set_exactly_when_failed",
        ),
        *(
            (
                "uploaded",
                processing_status,
                ("authority_id",),
                {"error_code": "internal_error"},
                "error_code_set_exactly_when_failed",
            )
            for processing_status in ("queued", "processing", "ready")
        ),
        (
            "uploaded",
            "processing",
            ("authority_id", "recognised_authority_id"),
            {},
            "recognition_has_authority_and_confidence",
        ),
        (
            "uploaded",
            "processing",
            ("authority_id",),
            {"authority_recognition_confidence": "high"},
            "recognition_has_authority_and_confidence",
        ),
        (
            "uploaded",
            "processing",
            ("recognised_authority_id",),
            {"authority_recognition_confidence": "high"},
            "recognition_needs_authority_id",
        ),
        ("uploaded", "ready", (), {}, "ready_upload_has_authority_and_text"),
        (
            "uploaded",
            "ready",
            ("authority_id",),
            {"extracted_text_encrypted": None},
            "ready_upload_has_authority_and_text",
        ),
        *(
            (
                "composed",
                processing_status,
                ("authority_id",),
                {},
                "composed_is_ready",
            )
            for processing_status in ("queued", "processing", "failed")
        ),
        ("composed", "ready", (), {}, "composed_has_authority_id"),
        (
            "composed",
            "ready",
            ("authority_id",),
            {"extracted_text_encrypted": INVENTED_ENCRYPTED_VALUE},
            "composed_has_no_text_or_letter_date",
        ),
        (
            "composed",
            "ready",
            ("authority_id",),
            {"letter_date": INVENTED_LETTER_DATE},
            "composed_has_no_text_or_letter_date",
        ),
        (
            "composed",
            "ready",
            ("authority_id", "recognised_authority_id"),
            {"authority_recognition_confidence": "high"},
            "composed_has_no_recognition_or_step",
        ),
        (
            "composed",
            "ready",
            ("authority_id",),
            {"processing_step": "analysing"},
            "composed_has_no_recognition_or_step",
        ),
    ],
)
async def test_letter_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    letter_kind: str,
    processing_status: str,
    authority_columns: tuple[str, ...],
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_letters_{check_name}"'):
        await _add_letter_with_authority(
            test_database_session,
            letter_kind,
            processing_status,
            authority_columns,
            **changed_values,
        )


@pytest.mark.parametrize(
    ("column_name", "constraint_name"),
    [
        ("user_id", "fk_letters_user_id_users"),
        ("authority_id", "fk_letters_authority_id_authorities"),
        ("recognised_authority_id", "fk_letters_recognised_authority_id_authorities"),
    ],
    ids=["user_id", "authority_id", "recognised_authority_id"],
)
async def test_insert_letter_fails_when_parent_is_unknown(
    test_database_session: AsyncSession, column_name: str, constraint_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: valid parents, and then one id that no row has.
    user = await add_new_user(test_database_session)
    authority = await add_new_authority(test_database_session)
    column_values: dict[str, object] = {
        "user_id": user.id,
        "letter_kind": "uploaded",
        "processing_status": "processing",
        "authority_id": authority.id,
        "recognised_authority_id": authority.id,
        "authority_recognition_confidence": "high",
        column_name: uuid4(),
    }

    # Act and assert
    with pytest.raises(IntegrityError, match=constraint_name):
        await add_and_flush(test_database_session, Letter(**column_values))


async def test_delete_user_is_refused_when_user_has_a_letter(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    letter = await add_new_letter(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_letters_user_id_users"):
        await test_database_session.execute(
            delete(User).where(User.id == letter.user_id)
        )


async def test_delete_authority_is_refused_when_a_letter_uses_it(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    letter = await add_new_letter(test_database_session, processing_status="ready")

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_letters_authority_id_authorities"):
        await test_database_session.execute(
            delete(Authority).where(Authority.id == letter.authority_id)
        )


async def test_delete_authority_is_refused_when_a_letter_was_recognised(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: the user has changed the authority after the recognition.
    recognised_authority = await add_new_authority(test_database_session)
    await add_new_letter(
        test_database_session,
        processing_status="ready",
        recognised_authority_id=recognised_authority.id,
        authority_recognition_confidence="low",
    )

    # Act and assert
    with pytest.raises(
        IntegrityError, match="fk_letters_recognised_authority_id_authorities"
    ):
        await test_database_session.execute(
            delete(Authority).where(Authority.id == recognised_authority.id)
        )


@pytest.mark.parametrize(
    ("constraint_name", "expected_definition"),
    [
        (
            "fk_letters_user_id_users",
            "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT",
        ),
        (
            "fk_letters_authority_id_authorities",
            "FOREIGN KEY (authority_id) REFERENCES authorities(id) ON DELETE RESTRICT",
        ),
        (
            "fk_letters_recognised_authority_id_authorities",
            "FOREIGN KEY (recognised_authority_id) REFERENCES authorities(id) "
            "ON DELETE RESTRICT",
        ),
        (
            "fk_transactions_letter_id_letters",
            "FOREIGN KEY (letter_id) REFERENCES letters(id) ON DELETE SET NULL",
        ),
    ],
    ids=["user_id", "authority_id", "recognised_authority_id", "transactions"],
)
async def test_foreign_keys_of_letters_use_the_delete_rules(
    test_database_session: AsyncSession, constraint_name: str, expected_definition: str
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, constraint_name
    )

    # Assert: RESTRICT, not the default NO ACTION.
    assert foreign_key_definition == expected_definition


async def test_delete_letter_keeps_its_transaction_and_token_usages(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("H-04")

    # Arrange
    letter = await add_new_letter(test_database_session)
    transaction = build_transaction(letter.user_id, letter_id=letter.id)
    await add_and_flush(test_database_session, transaction)
    token_usage = build_token_usage(transaction.id)
    await add_and_flush(test_database_session, token_usage)
    letter_id_before = transaction.letter_id

    # Act
    await test_database_session.execute(delete(Letter).where(Letter.id == letter.id))

    # Assert: the limits and the costs still count.
    await test_database_session.refresh(transaction)
    await test_database_session.refresh(token_usage)
    assert letter_id_before == letter.id
    assert transaction.letter_id is None
    assert token_usage.transaction_id == transaction.id
    assert await count_rows(test_database_session, Letter) == 0
    assert await count_rows(test_database_session, Transaction) == 1
    assert await count_rows(test_database_session, TokenUsage) == 1


async def test_insert_transaction_fails_when_letter_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    user = await add_new_user(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_transactions_letter_id_letters"):
        await add_and_flush(
            test_database_session, build_transaction(user.id, letter_id=uuid4())
        )


async def test_update_letter_sets_updated_at(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: an old time, because `now()` stays the same in one transaction.
    old_time = datetime(2026, 1, 1, tzinfo=UTC)
    letter = await add_new_letter(test_database_session, updated_at=old_time)
    updated_at_before = letter.updated_at

    # Act
    letter.processing_status = LetterProcessingStatus.PROCESSING
    await test_database_session.flush()

    # Assert
    current_time = await test_database_session.scalar(select(func.now()))
    assert updated_at_before == old_time
    assert letter.updated_at == current_time


async def test_letters_table_has_only_the_updated_at_trigger(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "letters"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER set_updated_at_on_letters "
        "BEFORE UPDATE ON public.letters "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_letters_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(test_database_session, "letters")

    # Assert
    assert index_definitions == EXPECTED_LETTERS_INDEX_DEFINITIONS


async def test_letters_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(test_database_session, "letters")

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_letters_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(test_database_session, "letters")

    # Assert
    assert database_check_names == read_model_check_names("letters")


def test_upgrade_revokes_letters_rights_when_default_rights_are_open(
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
            read_table_rights(migrated_test_database_url, "public.letters")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


def test_downgrade_removes_letters_and_upgrade_creates_them_again(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    def read_table_exists() -> bool:
        return asyncio.run(
            read_relation_exists(migrated_test_database_url, "public.letters")
        )

    # Arrange: a transaction that names a letter. Without its letter it must
    # not stop the next upgrade.
    asyncio.run(_save_letter_with_transaction(migrated_test_database_url))

    # Act and assert
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    assert read_table_exists() is False

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert read_table_exists() is True


def test_upload_key_migration_keeps_the_letters_in_both_directions(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    async def _read_columns(connection: AsyncConnection) -> list[dict[str, object]]:
        rows = await connection.execute(text("SELECT * FROM letters ORDER BY id"))
        return [dict(row) for row in rows.mappings()]

    def _read_letters() -> list[dict[str, object]]:
        return asyncio.run(
            use_own_connection(migrated_test_database_url, _read_columns)
        )

    # Arrange: two letters of one user, with everything that the upload saves.
    empty_test_database(migrated_test_database_url)
    asyncio.run(_save_two_uploaded_letters(migrated_test_database_url))
    letters_before = _read_letters()

    # Act and assert: only the two new columns are gone.
    command.downgrade(alembic_configuration_at_head, REVISION_BEFORE_UPLOAD_KEY)
    new_columns = {"upload_key", "files_stored_at"}
    assert _read_letters() == [
        {name: value for name, value in letter.items() if name not in new_columns}
        for letter in letters_before
    ]

    # Act and assert: letters without a key do not disturb each other.
    command.upgrade(alembic_configuration_at_head, "head")
    assert _read_letters() == [
        letter | dict.fromkeys(new_columns) for letter in letters_before
    ]


async def _save_two_uploaded_letters(database_url: SecretStr) -> None:
    user_id = uuid4()
    engine = create_database_engine(database_url)
    try:
        await save_and_commit_rows(engine, build_user(id=user_id))
        for _ in range(2):
            letter = build_letter(
                user_id, upload_key=uuid4(), files_stored_at=datetime.now(UTC)
            )
            await save_and_commit_rows(engine, letter)
    finally:
        await engine.dispose()


async def _save_letter_with_transaction(database_url: SecretStr) -> None:
    user_id, letter_id = uuid4(), uuid4()
    engine = create_database_engine(database_url)
    try:
        # One after the other: without a relationship between the models, a
        # session does not know which row must come first.
        for row in (
            build_user(id=user_id),
            build_letter(user_id, id=letter_id),
            build_transaction(user_id, letter_id=letter_id),
        ):
            await save_and_commit_rows(engine, row)
    finally:
        await engine.dispose()
