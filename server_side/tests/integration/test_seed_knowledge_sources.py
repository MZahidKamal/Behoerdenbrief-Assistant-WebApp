"""Integration tests: the seed of the knowledge sources (T-192) on the TestDB.

The seed runs with every deployment. An entry of the seed file comes in only
once: its record in `seed_records` stays, also when an admin renames, changes
or deletes the row.
"""

from pathlib import Path
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.command_line import DEFAULT_SEED_FILE_PATH, _seed_initial_data_with_new_engine
from app.core.database import Base
from app.features.authorities.models import Authority
from app.features.billing.models import Plan
from app.features.initial_data import repository as initial_data_repository
from app.features.initial_data.models import SeedRecord
from app.features.knowledge.models import ApplicationSetting, KnowledgeSource
from app.initial_data_seed import load_initial_data, seed_initial_data_into_database
from tests.factories.authorities import build_authority
from tests.support.database_rows import add_and_flush, count_rows
from tests.support.seed_content import (
    INVENTED_PAGE_URL,
    INVENTED_TEXT,
    build_authority_entry,
    build_seed_content,
    build_text_block_entry,
    build_web_page_entry,
    check_seed_content,
    write_seed_text,
)

pytestmark = [allure.feature("knowledge"), allure.story("DATA_MODEL §12")]

PAGE_KEY = "source:jobcenter:page"
TEXT_KEY = "source:jobcenter:text"


@pytest.fixture
def seed_folder(tmp_path: Path) -> Path:
    """An invented seed folder with one text block."""
    write_seed_text(tmp_path)
    return tmp_path


async def _run_seed(session: AsyncSession, seed_folder: Path, **entries: object) -> int:
    # Without `entries` the file holds the Jobcenter, one page and one text.
    content = build_seed_content(
        web_pages=[build_web_page_entry()], text_blocks=[build_text_block_entry()]
    )
    return await seed_initial_data_into_database(
        session, check_seed_content(content | entries, seed_folder)
    )


async def _read_rows(
    session: AsyncSession, model: type[Base]
) -> list[dict[str, object]]:
    # Every column of every row, fresh from the database.
    rows = await session.execute(
        select(*model.__table__.columns).order_by(*model.__table__.primary_key)
    )
    return [dict(row) for row in rows.mappings()]


async def _read_titles_with_authority_id(
    session: AsyncSession,
) -> dict[str, UUID]:
    rows = await session.execute(
        select(KnowledgeSource.title, KnowledgeSource.authority_id)
    )
    return {title: authority_id for title, authority_id in rows}


async def test_seed_fills_an_empty_database_with_all_launch_sources(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange: the committed seed file.
    initial_data = load_initial_data(DEFAULT_SEED_FILE_PATH)

    # Act
    exit_code = await seed_initial_data_into_database(
        test_database_session, initial_data
    )

    # Assert: every source waits for the worker, at the right authority.
    rows = await test_database_session.execute(
        select(
            Authority.display_name,
            KnowledgeSource.source_type,
            KnowledgeSource.title,
            KnowledgeSource.source_url,
            KnowledgeSource.text_content,
            KnowledgeSource.storage_path,
            KnowledgeSource.indexing_status,
        ).join(Authority, Authority.id == KnowledgeSource.authority_id)
    )
    names_by_key = {
        authority.seed_key: authority.display_name
        for authority in initial_data.authorities
    }
    expected_rows = {
        (names_by_key[p.authority], "url", p.title, p.source_url, None, None, "pending")
        for p in initial_data.web_pages
    } | {
        (
            names_by_key[t.authority],
            "text",
            t.title,
            None,
            t.text_content,
            None,
            "pending",
        )
        for t in initial_data.text_blocks
    }
    found_rows = [tuple(row) for row in rows]
    assert exit_code == 0
    assert len(found_rows) == len(expected_rows) == 82
    assert set(found_rows) == expected_rows

    # Assert: each record names the row of its key.
    recorded_row_ids = await initial_data_repository.list_recorded_row_ids(
        test_database_session
    )
    title_by_id = {
        source_id: title
        for source_id, title in await test_database_session.execute(
            select(KnowledgeSource.id, KnowledgeSource.title)
        )
    }
    assert len(recorded_row_ids) == 6 + 82
    for initial_source in [*initial_data.web_pages, *initial_data.text_blocks]:
        source_id = recorded_row_ids[initial_source.seed_key]
        assert title_by_id[source_id] == initial_source.title

    output = capsys.readouterr().out
    assert "Knowledge sources inserted (82): " in output
    assert "Knowledge sources kept as they are (0): -\n" in output
    assert "left out, their authority is gone (0): -\n" in output
    assert "Setting recrawl_interval_days: inserted\n" in output


async def test_second_seed_run_changes_no_row(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange
    initial_data = load_initial_data(DEFAULT_SEED_FILE_PATH)
    models = (Authority, KnowledgeSource, SeedRecord, ApplicationSetting, Plan)
    await seed_initial_data_into_database(test_database_session, initial_data)
    rows_before = [await _read_rows(test_database_session, model) for model in models]
    capsys.readouterr()

    # Act
    exit_code = await seed_initial_data_into_database(
        test_database_session, initial_data
    )

    # Assert: the same ids, values and `updated_at`.
    rows_after = [await _read_rows(test_database_session, model) for model in models]
    output = capsys.readouterr().out
    assert exit_code == 0
    assert rows_after == rows_before
    assert "Knowledge sources inserted (0): -\n" in output
    assert "Knowledge sources kept as they are (82): " in output
    assert "Setting recrawl_interval_days: kept as it is\n" in output


async def test_seed_gives_its_sources_to_authorities_of_an_old_database(
    test_database_session: AsyncSession,
) -> None:
    # Arrange: the seed before T-192 had inserted only the six authorities.
    initial_data = load_initial_data(DEFAULT_SEED_FILE_PATH)
    for authority in initial_data.authorities:
        await add_and_flush(
            test_database_session,
            Authority(**authority.model_dump(exclude={"seed_key"})),
        )
    await test_database_session.commit()
    authorities_before = await _read_rows(test_database_session, Authority)

    # Act
    await seed_initial_data_into_database(test_database_session, initial_data)

    # Assert: no authority is new or changed, and every one has its sources.
    source_authority_ids = await test_database_session.scalars(
        select(KnowledgeSource.authority_id)
    )
    assert await _read_rows(test_database_session, Authority) == authorities_before
    assert set(source_authority_ids) == {row["id"] for row in authorities_before}
    assert await count_rows(test_database_session, SeedRecord) == 6 + 82


async def test_seed_finds_an_old_authority_in_other_case(
    test_database_session: AsyncSession, seed_folder: Path
) -> None:
    # Arrange
    authority = build_authority(display_name="JOBCENTER", is_active=False)
    await add_and_flush(test_database_session, authority)
    await test_database_session.commit()
    authorities_before = await _read_rows(test_database_session, Authority)

    # Act
    await _run_seed(test_database_session, seed_folder)

    # Assert: a deactivated authority gets its sources too and stays switched off.
    assert await _read_rows(test_database_session, Authority) == authorities_before
    assert await _read_titles_with_authority_id(test_database_session) == {
        "Invented page": authorities_before[0]["id"],
        "Invented text": authorities_before[0]["id"],
    }


async def test_seed_only_records_sources_that_an_admin_added_before(
    test_database_session: AsyncSession,
    seed_folder: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: the admin had added the page and the text with own contents.
    authority = build_authority(display_name="Jobcenter")
    await add_and_flush(test_database_session, authority)
    admin_page = KnowledgeSource(
        authority_id=authority.id,
        source_type="url",
        title="Title of the admin",
        source_url=INVENTED_PAGE_URL,
        indexing_status="pending",
    )
    admin_text = KnowledgeSource(
        authority_id=authority.id,
        source_type="text",
        title="Invented text",
        text_content="Text of the admin",
        indexing_status="pending",
    )
    await add_and_flush(test_database_session, admin_page)
    await add_and_flush(test_database_session, admin_text)
    await test_database_session.commit()
    sources_before = await _read_rows(test_database_session, KnowledgeSource)

    # Act
    await _run_seed(test_database_session, seed_folder)

    # Assert
    recorded_row_ids = await initial_data_repository.list_recorded_row_ids(
        test_database_session
    )
    assert await _read_rows(test_database_session, KnowledgeSource) == sources_before
    assert recorded_row_ids == {
        "authority:jobcenter": authority.id,
        PAGE_KEY: admin_page.id,
        TEXT_KEY: admin_text.id,
    }
    assert (
        f"Knowledge sources kept as they are (2): {TEXT_KEY}, {PAGE_KEY}\n"
        in capsys.readouterr().out
    )


async def test_seed_inserts_a_text_when_only_similar_sources_exist(
    test_database_session: AsyncSession, seed_folder: Path
) -> None:
    # Arrange: the same title at another authority, at a web page, and in
    # other case. None of them is this text.
    jobcenter = build_authority(display_name="Jobcenter")
    other_authority = build_authority(display_name="Invented authority")
    await add_and_flush(test_database_session, jobcenter)
    await add_and_flush(test_database_session, other_authority)
    for changed_values in (
        {"authority_id": other_authority.id, "text_content": "Other"},
        {
            "source_type": "url",
            "source_url": "https://example.com/",
            "text_content": None,
        },
        {"title": "INVENTED TEXT", "text_content": "Other"},
    ):
        source_values: dict[str, object] = {
            "authority_id": jobcenter.id,
            "source_type": "text",
            "title": "Invented text",
            "indexing_status": "pending",
        }
        await add_and_flush(
            test_database_session, KnowledgeSource(**source_values | changed_values)
        )
    await test_database_session.commit()

    # Act
    await _run_seed(test_database_session, seed_folder)

    # Assert
    text_contents = await test_database_session.scalars(
        select(KnowledgeSource.text_content).where(
            KnowledgeSource.authority_id == jobcenter.id,
            KnowledgeSource.title == "Invented text",
            KnowledgeSource.source_type == "text",
        )
    )
    assert text_contents.all() == [INVENTED_TEXT]


async def test_seed_records_the_oldest_of_two_texts_with_its_title(
    test_database_session: AsyncSession, seed_folder: Path
) -> None:
    # Arrange: no unique rule holds the title of a text.
    authority = build_authority(display_name="Jobcenter")
    await add_and_flush(test_database_session, authority)
    sources = [
        KnowledgeSource(
            authority_id=authority.id,
            source_type="text",
            title="Invented text",
            text_content=f"Text {number}",
            indexing_status="pending",
        )
        for number in range(2)
    ]
    for source in sources:
        # A commit ends the transaction, so each row has its own `created_at`.
        await add_and_flush(test_database_session, source)
        await test_database_session.commit()

    # Act
    await _run_seed(test_database_session, seed_folder)

    # Assert
    recorded_row_ids = await initial_data_repository.list_recorded_row_ids(
        test_database_session
    )
    assert recorded_row_ids[TEXT_KEY] == sources[0].id


async def test_seed_adds_a_later_source_to_a_renamed_authority(
    test_database_session: AsyncSession,
    seed_folder: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: the first deployment, and then an admin renames the authority.
    await _run_seed(test_database_session, seed_folder)
    await test_database_session.execute(
        update(Authority).values(display_name="Jobcenter Berlin")
    )
    await test_database_session.commit()
    [authority_before] = await _read_rows(test_database_session, Authority)
    capsys.readouterr()

    # Act: the next version of the file has one more page.
    later_page = build_web_page_entry(
        "source:jobcenter:later-page",
        title="Later page",
        source_url="https://www.gesetze-im-internet.de/sgb_1/__66.html",
    )
    await _run_seed(
        test_database_session,
        seed_folder,
        web_pages=[build_web_page_entry(), later_page],
    )

    # Assert: no second authority with the old name comes back.
    assert await _read_rows(test_database_session, Authority) == [authority_before]
    assert await _read_titles_with_authority_id(test_database_session) == {
        "Invented page": authority_before["id"],
        "Invented text": authority_before["id"],
        "Later page": authority_before["id"],
    }
    assert (
        "Knowledge sources inserted (1): source:jobcenter:later-page\n"
        in capsys.readouterr().out
    )


async def test_seed_keeps_an_authority_switched_off(
    test_database_session: AsyncSession, seed_folder: Path
) -> None:
    # Arrange
    await _run_seed(test_database_session, seed_folder)
    await test_database_session.execute(update(Authority).values(is_active=False))
    await test_database_session.commit()
    authorities_before = await _read_rows(test_database_session, Authority)

    # Act
    await _run_seed(test_database_session, seed_folder)

    # Assert
    assert authorities_before[0]["is_active"] is False
    assert await _read_rows(test_database_session, Authority) == authorities_before


async def test_seed_brings_no_deleted_source_back(
    test_database_session: AsyncSession, seed_folder: Path
) -> None:
    # Arrange: an admin deletes the page and the text.
    await _run_seed(test_database_session, seed_folder)
    await test_database_session.execute(delete(KnowledgeSource))
    await test_database_session.commit()

    # Act
    await _run_seed(test_database_session, seed_folder)

    # Assert
    assert await count_rows(test_database_session, KnowledgeSource) == 0
    assert await count_rows(test_database_session, SeedRecord) == 3


async def test_seed_keeps_a_changed_title_text_and_address(
    test_database_session: AsyncSession, seed_folder: Path
) -> None:
    # Arrange: afterwards no row has the title or the address of the file.
    await _run_seed(test_database_session, seed_folder)
    await test_database_session.execute(
        update(KnowledgeSource)
        .where(KnowledgeSource.source_type == "text")
        .values(title="Title of the admin", text_content="Text of the admin")
    )
    await test_database_session.execute(
        update(KnowledgeSource)
        .where(KnowledgeSource.source_type == "url")
        .values(title="Page of the admin", source_url="https://example.com/")
    )
    await test_database_session.commit()
    sources_before = await _read_rows(test_database_session, KnowledgeSource)

    # Act
    await _run_seed(test_database_session, seed_folder)

    # Assert
    assert len(sources_before) == 2
    assert await _read_rows(test_database_session, KnowledgeSource) == sources_before


async def test_seed_ignores_a_new_text_under_a_recorded_key(
    test_database_session: AsyncSession, seed_folder: Path
) -> None:
    # Arrange
    await _run_seed(test_database_session, seed_folder)
    sources_before = await _read_rows(test_database_session, KnowledgeSource)
    write_seed_text(seed_folder, "Ein neuer Text.")

    # Act: the next version of the file has a new title and a new text.
    await _run_seed(
        test_database_session,
        seed_folder,
        text_blocks=[build_text_block_entry(title="New title")],
    )

    # Assert: only an admin changes a saved source.
    assert await _read_rows(test_database_session, KnowledgeSource) == sources_before


async def test_seed_leaves_a_source_out_when_its_authority_is_gone(
    test_database_session: AsyncSession,
    seed_folder: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: the authority was recorded once, and then its row was deleted.
    await _run_seed(test_database_session, seed_folder, web_pages=[], text_blocks=[])
    await test_database_session.execute(delete(Authority))
    await test_database_session.commit()
    capsys.readouterr()

    # Act: another authority of the file still gets its source.
    exit_code = await _run_seed(
        test_database_session,
        seed_folder,
        authorities=[
            build_authority_entry(),
            build_authority_entry("authority:wohnungsamt", display_name="Wohnungsamt"),
        ],
        web_pages=[
            build_web_page_entry(),
            build_web_page_entry(
                "source:wohnungsamt:page",
                authority="authority:wohnungsamt",
                title="Other page",
            ),
        ],
    )

    # Assert: the output names both, and no record hides them later.
    recorded_row_ids = await initial_data_repository.list_recorded_row_ids(
        test_database_session
    )
    titles = await _read_titles_with_authority_id(test_database_session)
    assert exit_code == 0
    assert list(titles) == ["Other page"]
    assert recorded_row_ids.keys() == {
        "authority:jobcenter",
        "authority:wohnungsamt",
        "source:wohnungsamt:page",
    }
    assert (
        "Knowledge sources left out, their authority is gone (2): "
        f"{TEXT_KEY}, {PAGE_KEY}\n"
    ) in capsys.readouterr().out


async def test_seed_saves_nothing_when_a_source_fails(
    test_database_session: AsyncSession,
    migrated_test_database_url: SecretStr,
    seed_folder: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: the authority and the first source are inserted, then it fails.
    create_seed_record = initial_data_repository.create_seed_record

    async def fail_at_the_page(
        session: AsyncSession, *, seed_key: str, row_id: UUID
    ) -> None:
        if seed_key == PAGE_KEY:
            raise RuntimeError("invented failure")
        await create_seed_record(session, seed_key=seed_key, row_id=row_id)

    monkeypatch.setattr(initial_data_repository, "create_seed_record", fail_at_the_page)
    content = build_seed_content(
        web_pages=[build_web_page_entry()], text_blocks=[build_text_block_entry()]
    )

    # Act
    with pytest.raises(RuntimeError, match="invented failure"):
        await _seed_initial_data_with_new_engine(
            migrated_test_database_url, check_seed_content(content, seed_folder)
        )

    # Assert
    for model in (Authority, KnowledgeSource, SeedRecord, ApplicationSetting, Plan):
        assert await count_rows(test_database_session, model) == 0


async def test_seed_inserts_the_recrawl_interval_of_30_days(
    test_database_session: AsyncSession, seed_folder: Path
) -> None:
    # Act
    await _run_seed(test_database_session, seed_folder)

    # Assert
    settings = await test_database_session.execute(
        select(ApplicationSetting.setting_key, ApplicationSetting.setting_value)
    )
    assert [tuple(setting) for setting in settings] == [("recrawl_interval_days", 30)]


async def test_seed_keeps_the_recrawl_interval_of_the_admin(
    test_database_session: AsyncSession, seed_folder: Path
) -> None:
    # Arrange
    await add_and_flush(
        test_database_session,
        ApplicationSetting(setting_key="recrawl_interval_days", setting_value=7),
    )
    await test_database_session.commit()
    settings_before = await _read_rows(test_database_session, ApplicationSetting)

    # Act
    await _run_seed(test_database_session, seed_folder)

    # Assert
    assert (
        await _read_rows(test_database_session, ApplicationSetting) == settings_before
    )
    assert settings_before[0]["setting_value"] == 7
