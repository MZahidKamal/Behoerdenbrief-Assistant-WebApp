"""Integration tests: the table `letter_explanations` (T-214) on the TestDB.

Most tests write rows through the model `LetterExplanation` with a real
session, so the model and the migration are checked together. A refused row
must name its own constraint, so a test can never pass because of another
error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.letters.constants import ExplanationConfidenceLevel
from app.features.letters.models import LetterExplanation
from tests.factories.letters import (
    build_letter_explanation,
    build_letter_explanation_column_values,
)
from tests.support.database_rows import add_and_flush, add_new_letter, count_rows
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

pytestmark = [allure.feature("letters")]

TABLE_STORY = "DATA_MODEL §3.5"

# The migration just before `add_letter_explanations_table`.
PREVIOUS_MIGRATION_REVISION_ID = "2553c16cba4d"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_LETTER_EXPLANATIONS_INDEX_DEFINITIONS = [
    "CREATE UNIQUE INDEX pk_letter_explanations "
    "ON public.letter_explanations USING btree (id)",
    "CREATE UNIQUE INDEX uq_letter_explanations_letter_id "
    "ON public.letter_explanations USING btree (letter_id)",
]


async def _add_explanation(
    session: AsyncSession, **column_values: object
) -> LetterExplanation:
    letter = await add_new_letter(session)
    explanation = build_letter_explanation(letter.id, **column_values)
    await add_and_flush(session, explanation)
    return explanation


async def test_explanation_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    explanation = await _add_explanation(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(explanation.id, UUID)
    assert explanation.created_at == current_time
    assert explanation.uncertainty_note_encrypted is None
    assert explanation.reply_needed_reason_encrypted is None


@pytest.mark.parametrize(
    "missing_column_name",
    [
        "letter_id",
        "summary_encrypted",
        "required_actions_encrypted",
        "confidence_level",
        "source_references",
        "is_uncertain",
        "official_sources_found",
    ],
)
async def test_insert_explanation_fails_when_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    letter = await add_new_letter(test_database_session)
    column_values = build_letter_explanation_column_values(letter.id)
    del column_values[missing_column_name]
    letter_explanations_table = Base.metadata.tables["letter_explanations"]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(letter_explanations_table).values(column_values)
        )


@pytest.mark.parametrize(
    ("confidence_level", "official_sources_found", "is_uncertain"),
    [
        ("high", True, False),
        ("medium", True, False),
        # A poor readability makes a sure explanation uncertain.
        ("high", True, True),
        ("low", True, True),
        ("high", False, True),
        ("low", False, True),
    ],
)
async def test_explanation_accepts_every_valid_combination(
    test_database_session: AsyncSession,
    confidence_level: str,
    official_sources_found: bool,
    is_uncertain: bool,
) -> None:
    allure.dynamic.story("RAG §8.2")

    # Act
    await _add_explanation(
        test_database_session,
        confidence_level=confidence_level,
        official_sources_found=official_sources_found,
        is_uncertain=is_uncertain,
    )

    # Assert
    assert await count_rows(test_database_session, LetterExplanation) == 1


async def test_explanation_accepts_an_empty_source_list(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RAG §8.2")

    # Act: no official source was found.
    explanation = await _add_explanation(
        test_database_session,
        source_references=[],
        official_sources_found=False,
        is_uncertain=True,
    )

    # Assert
    await test_database_session.refresh(explanation)
    assert explanation.source_references == []


async def test_allowed_confidence_levels_match_the_constants(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, "ck_letter_explanations_confidence_level_allowed_values"
    )

    # Assert
    assert database_values == sorted(ExplanationConfidenceLevel)


@pytest.mark.parametrize(
    ("changed_values", "check_name"),
    [
        ({"confidence_level": "sure"}, "confidence_level_allowed_values"),
        ({"source_references": {}}, "source_references_is_array"),
        ({"source_references": "a link"}, "source_references_is_array"),
        # Python `None` is saved as the JSON value `null`, not as SQL NULL.
        ({"source_references": None}, "source_references_is_array"),
        ({"confidence_level": "low"}, "uncertain_when_low_or_without_sources"),
        ({"official_sources_found": False}, "uncertain_when_low_or_without_sources"),
    ],
    ids=["level", "object", "text", "json_null", "low_but_sure", "no_source_but_sure"],
)
async def test_explanation_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_letter_explanations_{check_name}"'):
        await _add_explanation(test_database_session, **changed_values)


async def test_second_explanation_of_a_letter_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    explanation = await _add_explanation(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_letter_explanations_letter_id"):
        await add_and_flush(
            test_database_session, build_letter_explanation(explanation.letter_id)
        )


async def test_explanation_can_be_encrypted_again(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("SECURITY §5.3")

    # Arrange
    explanation = await _add_explanation(test_database_session)
    new_value = b"\x02invented encrypted bytes"

    # Act: no trigger refuses this update.
    explanation.summary_encrypted = new_value
    await test_database_session.flush()

    # Assert
    await test_database_session.refresh(explanation)
    assert explanation.summary_encrypted == new_value


async def test_insert_explanation_fails_when_letter_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: an id that no `letters` row has.
    with pytest.raises(
        IntegrityError, match="fk_letter_explanations_letter_id_letters"
    ):
        await add_and_flush(test_database_session, build_letter_explanation(uuid4()))


async def test_foreign_key_of_explanations_uses_cascade(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, "fk_letter_explanations_letter_id_letters"
    )

    # Assert
    assert foreign_key_definition == (
        "FOREIGN KEY (letter_id) REFERENCES letters(id) ON DELETE CASCADE"
    )


async def test_explanations_table_has_no_trigger(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "letter_explanations"
    )

    # Assert
    assert trigger_definitions == []


async def test_explanations_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "letter_explanations"
    )

    # Assert
    assert index_definitions == EXPECTED_LETTER_EXPLANATIONS_INDEX_DEFINITIONS


async def test_explanations_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "letter_explanations"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_explanations_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(
        test_database_session, "letter_explanations"
    )

    # Assert
    assert database_check_names == read_model_check_names("letter_explanations")


def test_upgrade_revokes_explanations_rights_when_rights_are_open(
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
            read_table_rights(migrated_test_database_url, "public.letter_explanations")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)
