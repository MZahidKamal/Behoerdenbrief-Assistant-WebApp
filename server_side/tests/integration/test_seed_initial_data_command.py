"""Integration tests: the developer command `seed_initial_data` on the TestDB."""

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.command_line import DEFAULT_SEED_FILE_PATH, _seed_initial_data_with_new_engine
from app.features.admin.models import AdminAuditLog
from app.features.authorities.models import Authority
from app.initial_data_seed import load_initial_data, seed_initial_data_into_database
from tests.factories.authorities import build_authority

pytestmark = [allure.feature("authorities")]

SEED_DATA_STORY = "DATA_MODEL §12"
LAUNCH_AUTHORITY_NAMES = (
    "Techniker Krankenkasse (TK)",
    "Jobcenter",
    "Agentur für Arbeit",
    "Wohngeldstelle",
    "Wohnungsamt",
    "Familienkasse",
)
JOINED_LAUNCH_AUTHORITY_NAMES = ", ".join(LAUNCH_AUTHORITY_NAMES)


async def _read_authority_rows(
    database_session: AsyncSession,
) -> dict[str, tuple[object, ...]]:
    # Fresh values from the database, not the objects the session holds.
    authorities = await database_session.scalars(
        select(Authority).execution_options(populate_existing=True)
    )
    return {
        authority.display_name: (
            authority.id,
            authority.description,
            authority.alternative_names,
            authority.is_active,
            authority.updated_at,
        )
        for authority in authorities
    }


async def test_seed_inserts_six_launch_authorities_when_table_is_empty(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange: the committed seed file; the table is empty.
    initial_data = load_initial_data(DEFAULT_SEED_FILE_PATH)

    # Act
    exit_code = await seed_initial_data_into_database(
        test_database_session, initial_data
    )

    # Assert: one active row per file entry, with the file's other names.
    authority_rows = await _read_authority_rows(test_database_session)
    assert exit_code == 0
    assert sorted(authority_rows) == sorted(LAUNCH_AUTHORITY_NAMES)
    for initial_authority in initial_data.authorities:
        _, description, alternative_names, is_active, _ = authority_rows[
            initial_authority.display_name
        ]
        assert description is None
        assert alternative_names == initial_authority.alternative_names
        assert is_active is True
    output = capsys.readouterr().out
    assert output.startswith(
        f"Authorities inserted (6): {JOINED_LAUNCH_AUTHORITY_NAMES}\n"
        "Authorities kept as they are (0): -\n"
        "Knowledge sources inserted ("
    )
    assert output.endswith(
        "Setting recrawl_interval_days: inserted\n"
        "Plans inserted (2): Free trial, Monthly\n"
        "Plans kept as they are (0): -\n"
    )


async def test_seed_changes_nothing_when_run_a_second_time(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange: a first run.
    initial_data = load_initial_data(DEFAULT_SEED_FILE_PATH)
    await seed_initial_data_into_database(test_database_session, initial_data)
    rows_after_first_run = await _read_authority_rows(test_database_session)
    capsys.readouterr()

    # Act
    exit_code = await seed_initial_data_into_database(
        test_database_session, initial_data
    )

    # Assert: same ids, values and `updated_at`; all six are kept.
    assert exit_code == 0
    assert await _read_authority_rows(test_database_session) == rows_after_first_run
    output = capsys.readouterr().out
    assert output.startswith(
        "Authorities inserted (0): -\n"
        f"Authorities kept as they are (6): {JOINED_LAUNCH_AUTHORITY_NAMES}\n"
        "Knowledge sources inserted (0): -\n"
    )
    assert output.endswith(
        "Setting recrawl_interval_days: kept as it is\n"
        "Plans inserted (0): -\n"
        "Plans kept as they are (2): Free trial, Monthly\n"
    )


async def test_seed_keeps_admin_changes_of_existing_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange: the admin changed "Jobcenter" before the seed runs.
    test_database_session.add(
        build_authority(
            display_name="Jobcenter",
            description="Invented admin description",
            alternative_names=["Invented other name"],
            is_active=False,
        )
    )
    await test_database_session.commit()
    jobcenter_row_before = (await _read_authority_rows(test_database_session))[
        "Jobcenter"
    ]

    # Act
    exit_code = await seed_initial_data_into_database(
        test_database_session, load_initial_data(DEFAULT_SEED_FILE_PATH)
    )

    # Assert: the admin's row is unchanged; the other five are inserted.
    authority_rows = await _read_authority_rows(test_database_session)
    assert exit_code == 0
    assert authority_rows["Jobcenter"] == jobcenter_row_before
    assert sorted(authority_rows) == sorted(LAUNCH_AUTHORITY_NAMES)


async def test_seed_skips_launch_name_that_exists_in_other_case(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange: "JOBCENTER" exists; the unique index ignores case.
    test_database_session.add(build_authority(display_name="JOBCENTER"))
    await test_database_session.commit()

    # Act
    exit_code = await seed_initial_data_into_database(
        test_database_session, load_initial_data(DEFAULT_SEED_FILE_PATH)
    )

    # Assert: no second Jobcenter row.
    authority_rows = await _read_authority_rows(test_database_session)
    assert exit_code == 0
    assert "Jobcenter" not in authority_rows
    assert len(authority_rows) == 6


async def test_seed_writes_no_admin_audit_entry(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Act
    await seed_initial_data_into_database(
        test_database_session, load_initial_data(DEFAULT_SEED_FILE_PATH)
    )

    # Assert: the seed is not an admin action (DATA_MODEL §3.10).
    audit_entry_count = (
        await test_database_session.execute(
            select(func.count()).select_from(AdminAuditLog)
        )
    ).scalar_one()
    assert audit_entry_count == 0


async def test_seed_with_new_engine_inserts_authorities_and_returns_0(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Act: the runner opens its own engine and session, and commits.
    exit_code = await _seed_initial_data_with_new_engine(
        migrated_test_database_url, load_initial_data(DEFAULT_SEED_FILE_PATH)
    )

    # Assert: this session sees the committed rows.
    authority_rows = await _read_authority_rows(test_database_session)
    assert exit_code == 0
    assert sorted(authority_rows) == sorted(LAUNCH_AUTHORITY_NAMES)
