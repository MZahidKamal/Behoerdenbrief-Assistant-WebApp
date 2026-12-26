"""Integration tests: the table `knowledge_sources` (T-167) on the TestDB.

Most tests write rows through the model `KnowledgeSource` with a real session,
so the model and the migration are checked together. A refused row must name its
own constraint, so a test can never pass because of another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
import secrets
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base, create_database_engine
from app.core.exceptions import CommonErrorCode
from app.features.authorities.models import Authority
from app.features.knowledge.constants import (
    IndexingStatus,
    KnowledgeSourceErrorCode,
    KnowledgeSourceType,
)
from app.features.knowledge.models import KnowledgeSource
from tests.factories.authorities import build_authority
from tests.factories.knowledge import (
    INVENTED_CONTENT_HASH,
    INVENTED_INDEXING_TIME,
    build_knowledge_source,
    build_knowledge_source_column_values,
)
from tests.factories.transactions import build_token_usage
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_knowledge_source,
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

pytestmark = [allure.feature("knowledge")]

TABLE_STORY = "DATA_MODEL §3.3"

# The migration just before `add_knowledge_sources_table`.
PREVIOUS_MIGRATION_REVISION_ID = "8a57fd44357e"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_KNOWLEDGE_SOURCES_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_knowledge_sources_next_crawl_at "
    "ON public.knowledge_sources USING btree (next_crawl_at) "
    "WHERE (source_type = 'url'::text)",
    "CREATE UNIQUE INDEX pk_knowledge_sources "
    "ON public.knowledge_sources USING btree (id)",
    "CREATE UNIQUE INDEX uq_knowledge_sources_authority_id_source_url "
    "ON public.knowledge_sources USING btree (authority_id, source_url)",
    "CREATE UNIQUE INDEX uq_knowledge_sources_id_authority_id "
    "ON public.knowledge_sources USING btree (id, authority_id)",
]

# The printable ASCII characters without the space, written by their numbers.
PRINTABLE_ASCII_CHARACTERS = "".join(chr(number) for number in range(33, 127))


def _build_random_source_url(character_count: int) -> str:
    # Random characters cannot be compressed, so the index entry has its
    # largest possible size.
    address_start = "https://"
    random_characters = (
        secrets.choice(PRINTABLE_ASCII_CHARACTERS)
        for _ in range(character_count - len(address_start))
    )
    return address_start + "".join(random_characters)


async def test_knowledge_source_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    knowledge_source = await add_new_knowledge_source(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(knowledge_source.id, UUID)
    assert knowledge_source.work_start_count == 0
    assert knowledge_source.created_at == current_time
    assert knowledge_source.updated_at == current_time
    assert knowledge_source.content_hash is None
    assert knowledge_source.error_code is None
    assert knowledge_source.last_indexed_at is None
    assert knowledge_source.next_crawl_at is None
    assert knowledge_source.page_count is None
    assert knowledge_source.empty_page_count is None
    assert knowledge_source.skipped_document_count is None


@pytest.mark.parametrize(
    "missing_column_name",
    ["authority_id", "source_type", "title", "indexing_status"],
)
async def test_insert_source_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    authority = await add_new_authority(test_database_session)
    column_values = build_knowledge_source_column_values(authority.id)
    del column_values[missing_column_name]
    knowledge_sources_table = Base.metadata.tables["knowledge_sources"]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(knowledge_sources_table).values(column_values)
        )


@pytest.mark.parametrize("indexing_status", list(IndexingStatus))
@pytest.mark.parametrize("source_type", list(KnowledgeSourceType))
async def test_source_accepts_every_type_with_every_status(
    test_database_session: AsyncSession,
    source_type: KnowledgeSourceType,
    indexing_status: IndexingStatus,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    await add_new_knowledge_source(test_database_session, source_type, indexing_status)

    # Assert
    assert await count_rows(test_database_session, KnowledgeSource) == 1


@pytest.mark.parametrize("error_code", list(KnowledgeSourceErrorCode))
async def test_failed_source_accepts_every_error_code(
    test_database_session: AsyncSession, error_code: KnowledgeSourceErrorCode
) -> None:
    allure.dynamic.story("RAG §4")

    # Act
    knowledge_source = await add_new_knowledge_source(
        test_database_session, indexing_status="failed", error_code=error_code
    )

    # Assert
    assert knowledge_source.error_code == error_code


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [
        ("source_type", KnowledgeSourceType),
        ("indexing_status", IndexingStatus),
        ("error_code", KnowledgeSourceErrorCode),
    ],
    ids=["source_type", "indexing_status", "error_code"],
)
async def test_allowed_values_of_sources_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_knowledge_sources_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


def test_error_codes_contain_the_code_of_the_background_work() -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Assert: `claim_background_work` stores this code after too many starts.
    assert KnowledgeSourceErrorCode.INTERNAL_ERROR == str(
        CommonErrorCode.INTERNAL_ERROR
    )


@pytest.mark.parametrize(
    ("source_type", "indexing_status", "changed_values"),
    [
        ("url", "pending", {"title": "T"}),
        ("url", "pending", {"title": "T" * 300}),
        ("url", "pending", {"source_url": "https://a"}),
        ("url", "pending", {"next_crawl_at": INVENTED_INDEXING_TIME}),
        # An edited source waits again and keeps its old hash and time.
        (
            "text",
            "pending",
            {
                "content_hash": INVENTED_CONTENT_HASH,
                "last_indexed_at": INVENTED_INDEXING_TIME,
            },
        ),
        ("pdf", "pending", {"page_count": 0, "empty_page_count": 0}),
        ("pdf", "pending", {"page_count": 3, "empty_page_count": 3}),
        ("url", "pending", {"skipped_document_count": 0}),
    ],
    ids=[
        "shortest_title",
        "longest_title",
        "shortest_source_url",
        "next_crawl_at_for_url",
        "pending_after_indexed",
        "no_pages",
        "all_pages_empty",
        "no_skipped_documents",
    ],
)
async def test_source_accepts_values_at_the_limits(
    test_database_session: AsyncSession,
    source_type: str,
    indexing_status: str,
    changed_values: dict[str, object],
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    await add_new_knowledge_source(
        test_database_session, source_type, indexing_status, **changed_values
    )

    # Assert
    assert await count_rows(test_database_session, KnowledgeSource) == 1


async def test_source_accepts_a_random_source_url_with_2000_characters(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Arrange
    longest_source_url = _build_random_source_url(2000)

    # Act: the row also needs an entry in the unique index.
    knowledge_source = await add_new_knowledge_source(
        test_database_session, source_url=longest_source_url
    )

    # Assert
    assert len(longest_source_url) == 2000
    assert knowledge_source.source_url == longest_source_url


@pytest.mark.parametrize(
    ("source_type", "indexing_status", "changed_values", "check_name"),
    [
        ("html", "pending", {}, "source_type_allowed_values"),
        ("url", "waiting", {}, "indexing_status_allowed_values"),
        ("url", "failed", {"error_code": "unknown"}, "error_code_allowed_values"),
        ("url", "pending", {"title": ""}, "title_length"),
        ("url", "pending", {"title": "T" * 301}, "title_length"),
        ("url", "pending", {"title": " Titel"}, "title_trimmed"),
        ("url", "pending", {"title": "Titel "}, "title_trimmed"),
        ("url", "pending", {"source_url": None}, "source_url_set_exactly_for_url"),
        (
            "pdf",
            "pending",
            {"source_url": "https://amt.example.test/"},
            "source_url_set_exactly_for_url",
        ),
        (
            "text",
            "pending",
            {"source_url": "https://amt.example.test/"},
            "source_url_set_exactly_for_url",
        ),
        ("pdf", "pending", {"storage_path": None}, "storage_path_set_exactly_for_pdf"),
        (
            "url",
            "pending",
            {"storage_path": "a.pdf"},
            "storage_path_set_exactly_for_pdf",
        ),
        (
            "text",
            "pending",
            {"storage_path": "a.pdf"},
            "storage_path_set_exactly_for_pdf",
        ),
        (
            "text",
            "pending",
            {"text_content": None},
            "text_content_set_exactly_for_text",
        ),
        (
            "url",
            "pending",
            {"text_content": "Text"},
            "text_content_set_exactly_for_text",
        ),
        (
            "pdf",
            "pending",
            {"text_content": "Text"},
            "text_content_set_exactly_for_text",
        ),
        ("pdf", "pending", {"storage_path": ""}, "storage_path_not_empty"),
        ("text", "pending", {"text_content": ""}, "text_content_not_empty"),
        ("url", "pending", {"content_hash": "a" * 63}, "content_hash_format"),
        ("url", "pending", {"content_hash": "a" * 65}, "content_hash_format"),
        ("url", "pending", {"content_hash": "A" * 64}, "content_hash_format"),
        ("url", "pending", {"content_hash": "g" * 64}, "content_hash_format"),
        ("url", "failed", {"error_code": None}, "error_code_set_exactly_when_failed"),
        (
            "url",
            "pending",
            {"error_code": "fetch_failed"},
            "error_code_set_exactly_when_failed",
        ),
        (
            "url",
            "processing",
            {"error_code": "fetch_failed"},
            "error_code_set_exactly_when_failed",
        ),
        (
            "url",
            "indexed",
            {"error_code": "fetch_failed"},
            "error_code_set_exactly_when_failed",
        ),
        (
            "pdf",
            "pending",
            {"next_crawl_at": INVENTED_INDEXING_TIME},
            "next_crawl_at_only_for_url",
        ),
        (
            "text",
            "pending",
            {"next_crawl_at": INVENTED_INDEXING_TIME},
            "next_crawl_at_only_for_url",
        ),
        (
            "url",
            "indexed",
            {"last_indexed_at": None},
            "indexed_has_time_and_content_hash",
        ),
        (
            "url",
            "indexed",
            {"content_hash": None},
            "indexed_has_time_and_content_hash",
        ),
        ("pdf", "pending", {"page_count": -1}, "page_count_not_negative"),
        (
            "pdf",
            "pending",
            {"page_count": 3, "empty_page_count": -1},
            "empty_page_count_not_negative",
        ),
        (
            "url",
            "pending",
            {"skipped_document_count": -1},
            "skipped_document_count_not_negative",
        ),
        (
            "pdf",
            "pending",
            {"page_count": 3, "empty_page_count": 4},
            "empty_page_count_at_most_page_count",
        ),
        # Without the number of pages, nobody can compare.
        (
            "pdf",
            "pending",
            {"empty_page_count": 0},
            "empty_page_count_at_most_page_count",
        ),
        ("url", "pending", {"embedding_model": ""}, "embedding_model_not_empty"),
        (
            "pdf",
            "pending",
            {"documents_kept_since": INVENTED_INDEXING_TIME},
            "documents_kept_since_only_for_url",
        ),
        (
            "text",
            "pending",
            {"documents_kept_since": INVENTED_INDEXING_TIME},
            "documents_kept_since_only_for_url",
        ),
    ],
)
async def test_source_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    source_type: str,
    indexing_status: str,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_knowledge_sources_{check_name}"'):
        await add_new_knowledge_source(
            test_database_session, source_type, indexing_status, **changed_values
        )


@pytest.mark.parametrize(
    "wrong_source_url",
    [
        "",
        "https://",
        "http://amt.example.test/seite",
        "https://amt.example.test/geb\u00fchren",
        "https://amt.example.test/\u09ac\u09be\u0982\u09b2\u09be",
        "https://amt.example.test/eine seite",
        "https://amt.example.test/eine\nseite",
        "https://amt.example.test/seite\n",
        "https://amt.example.test/seite\t",
        " https://amt.example.test/seite",
    ],
    ids=[
        "empty",
        "only_the_start",
        "http",
        "umlaut",
        "bengali_letter",
        "space",
        "line_break",
        "line_break_at_the_end",
        "tab_at_the_end",
        "space_at_the_start",
    ],
)
async def test_source_rejects_source_url_that_is_not_plain_https_address(
    test_database_session: AsyncSession, wrong_source_url: str
) -> None:
    allure.dynamic.story("API_DESIGN §5.3")

    # Act and assert
    with pytest.raises(
        IntegrityError, match='"ck_knowledge_sources_source_url_format"'
    ):
        await add_new_knowledge_source(
            test_database_session, source_url=wrong_source_url
        )


async def test_source_rejects_a_source_url_with_2001_characters(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Act and assert
    with pytest.raises(
        IntegrityError,
        match='"ck_knowledge_sources_source_url_at_most_2000_characters"',
    ):
        await add_new_knowledge_source(
            test_database_session, source_url=_build_random_source_url(2001)
        )


async def test_source_url_is_rejected_when_authority_has_it_already(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    knowledge_source = await add_new_knowledge_source(test_database_session)
    same_source = build_knowledge_source(
        knowledge_source.authority_id, source_url=knowledge_source.source_url
    )

    # Act and assert
    with pytest.raises(
        IntegrityError, match="uq_knowledge_sources_authority_id_source_url"
    ):
        await add_and_flush(test_database_session, same_source)


async def test_source_url_is_accepted_when_another_authority_has_it(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    knowledge_source = await add_new_knowledge_source(test_database_session)

    # Act: the helper makes a new authority for the second source.
    await add_new_knowledge_source(
        test_database_session, source_url=knowledge_source.source_url
    )

    # Assert
    assert await count_rows(test_database_session, KnowledgeSource) == 2


async def test_authority_can_have_many_sources_without_source_url(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    authority = await add_new_authority(test_database_session)

    # Act: the unique index does not compare missing addresses.
    for source_type in ("text", "text", "pdf", "pdf"):
        await add_and_flush(
            test_database_session, build_knowledge_source(authority.id, source_type)
        )

    # Assert
    assert await count_rows(test_database_session, KnowledgeSource) == 4


async def test_insert_source_fails_when_authority_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: an id that no `authorities` row has.
    with pytest.raises(
        IntegrityError, match="fk_knowledge_sources_authority_id_authorities"
    ):
        await add_and_flush(test_database_session, build_knowledge_source(uuid4()))


async def test_delete_authority_is_refused_when_it_has_a_source(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    knowledge_source = await add_new_knowledge_source(test_database_session)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="fk_knowledge_sources_authority_id_authorities"
    ):
        await test_database_session.execute(
            delete(Authority).where(Authority.id == knowledge_source.authority_id)
        )


async def test_foreign_key_to_authorities_uses_restrict(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, "fk_knowledge_sources_authority_id_authorities"
    )

    # Assert: RESTRICT, not the default NO ACTION.
    assert foreign_key_definition == (
        "FOREIGN KEY (authority_id) REFERENCES authorities(id) ON DELETE RESTRICT"
    )


async def test_update_source_sets_updated_at(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: an old time, because `now()` stays the same in one transaction.
    old_time = datetime(2026, 1, 1, tzinfo=UTC)
    knowledge_source = await add_new_knowledge_source(
        test_database_session, updated_at=old_time
    )
    updated_at_before = knowledge_source.updated_at

    # Act
    knowledge_source.title = "Neuer Titel"
    await test_database_session.flush()

    # Assert
    current_time = await test_database_session.scalar(select(func.now()))
    assert updated_at_before == old_time
    assert knowledge_source.updated_at == current_time


async def test_sources_table_has_only_the_updated_at_trigger(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "knowledge_sources"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER set_updated_at_on_knowledge_sources "
        "BEFORE UPDATE ON public.knowledge_sources "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_sources_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "knowledge_sources"
    )

    # Assert
    assert index_definitions == EXPECTED_KNOWLEDGE_SOURCES_INDEX_DEFINITIONS


async def test_sources_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "knowledge_sources"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_sources_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(
        test_database_session, "knowledge_sources"
    )

    # Assert
    assert database_check_names == read_model_check_names("knowledge_sources")


def test_upgrade_revokes_sources_rights_when_default_rights_are_open(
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
            read_table_rights(migrated_test_database_url, "public.knowledge_sources")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


def test_downgrade_removes_sources_and_upgrade_creates_them_again(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    def read_table_exists() -> bool:
        return asyncio.run(
            read_relation_exists(migrated_test_database_url, "public.knowledge_sources")
        )

    # Arrange: a usage row that names a source. Without its source it must not
    # stop the next upgrade.
    asyncio.run(_save_source_with_token_usage(migrated_test_database_url))

    # Act and assert
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    assert read_table_exists() is False

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert read_table_exists() is True


async def _save_source_with_token_usage(database_url: SecretStr) -> None:
    authority_id, knowledge_source_id = uuid4(), uuid4()
    engine = create_database_engine(database_url)
    try:
        await save_and_commit_rows(
            engine,
            build_authority(id=authority_id),
            build_knowledge_source(authority_id, id=knowledge_source_id),
            # The factory gives an ingestion no transaction, whatever id it gets.
            build_token_usage(
                uuid4(), "knowledge_ingestion", knowledge_source_id=knowledge_source_id
            ),
        )
    finally:
        await engine.dispose()
