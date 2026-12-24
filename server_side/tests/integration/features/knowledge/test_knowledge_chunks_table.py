"""Integration tests: the vector table `knowledge_chunks` (T-168) on the TestDB.

The tests write rows through the model `KnowledgeChunk` with a real session, so
the model and the migration are checked together. A refused row must name its
own constraint, so a test can never pass because of another error.

The searches here use `<=>` without the schema `extensions` and without an
extra setting. So these tests also prove in CI that the database finds the
operator of pgvector (MEMORY D-218).

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from math import cos
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import Float, delete, func, insert, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.authorities.models import Authority
from app.features.knowledge.constants import EMBEDDING_DIMENSION
from app.features.knowledge.models import KnowledgeChunk, KnowledgeSource
from tests.factories.knowledge import (
    build_embedding,
    build_knowledge_chunk,
    build_knowledge_chunk_column_values,
)
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_knowledge_source,
    count_rows,
)
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
    open_default_rights_at_revision,
    read_relation_exists,
)
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_check_names,
    read_constraint_definition,
    read_index_definitions,
    read_model_check_names,
    read_row_level_security,
    read_trigger_definitions,
)

pytestmark = [allure.feature("knowledge")]

TABLE_STORY = "DATA_MODEL §3.3"
VECTOR_TABLE_STORY = "DATA_MODEL §6"

# The migration just before `add_knowledge_chunks_table`.
PREVIOUS_MIGRATION_REVISION_ID = "514daad62230"

# The error code of Postgres for RAISE EXCEPTION.
TRIGGER_ERROR_SQLSTATE = "P0001"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_KNOWLEDGE_CHUNKS_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_knowledge_chunks_authority_id "
    "ON public.knowledge_chunks USING btree (authority_id)",
    "CREATE INDEX ix_knowledge_chunks_content_search_vector "
    "ON public.knowledge_chunks USING gin (content_search_vector)",
    "CREATE INDEX ix_knowledge_chunks_embedding "
    "ON public.knowledge_chunks USING hnsw (embedding vector_cosine_ops) "
    "WITH (m='16', ef_construction='64')",
    "CREATE UNIQUE INDEX pk_knowledge_chunks "
    "ON public.knowledge_chunks USING btree (id)",
    "CREATE UNIQUE INDEX uq_knowledge_chunks_knowledge_source_id_chunk_position "
    "ON public.knowledge_chunks USING btree (knowledge_source_id, chunk_position)",
]


async def _add_chunk(session: AsyncSession, **column_values: object) -> KnowledgeChunk:
    # A chunk of a new source of a new authority.
    knowledge_source = await add_new_knowledge_source(session)
    knowledge_chunk = build_knowledge_chunk(knowledge_source, **column_values)
    await add_and_flush(session, knowledge_chunk)
    return knowledge_chunk


async def test_chunk_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    knowledge_chunk = await _add_chunk(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(knowledge_chunk.id, UUID)
    assert knowledge_chunk.created_at == current_time
    assert knowledge_chunk.document_url is None
    assert knowledge_chunk.page_number is None
    assert knowledge_chunk.section_title is None


async def test_chunk_gives_the_saved_embedding_back(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(VECTOR_TABLE_STORY)

    # Arrange: numbers that a 32-bit float can hold exactly.
    saved_embedding = [0.5, -0.25, *([0.0] * 765), 2.0]
    await _add_chunk(test_database_session, embedding=saved_embedding)

    # Act
    stored_embedding = await test_database_session.scalar(
        select(KnowledgeChunk.embedding)
    )

    # Assert
    assert stored_embedding == saved_embedding


@pytest.mark.parametrize(
    "missing_column_name",
    [
        "knowledge_source_id",
        "authority_id",
        "chunk_position",
        "content",
        "embedding",
        "token_count",
    ],
)
async def test_insert_chunk_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    knowledge_source = await add_new_knowledge_source(test_database_session)
    column_values = build_knowledge_chunk_column_values(knowledge_source)
    del column_values[missing_column_name]
    knowledge_chunks_table = Base.metadata.tables["knowledge_chunks"]

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(knowledge_chunks_table).values(column_values)
        )


@pytest.mark.parametrize(
    "changed_values",
    [
        {"chunk_position": 0},
        {"page_number": 1},
        {"token_count": 1},
        {"content": "a"},
    ],
    ids=["chunk_position", "page_number", "token_count", "content"],
)
async def test_chunk_accepts_the_smallest_values(
    test_database_session: AsyncSession, changed_values: dict[str, object]
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    await _add_chunk(test_database_session, **changed_values)

    # Assert
    assert await count_rows(test_database_session, KnowledgeChunk) == 1


@pytest.mark.parametrize(
    ("changed_values", "check_name"),
    [
        ({"chunk_position": -1}, "chunk_position_not_negative"),
        ({"page_number": 0}, "page_number_at_least_one"),
        ({"token_count": 0}, "token_count_at_least_one"),
        ({"content": ""}, "content_not_empty"),
    ],
    ids=["chunk_position", "page_number", "token_count", "content"],
)
async def test_chunk_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_knowledge_chunks_{check_name}"'):
        await _add_chunk(test_database_session, **changed_values)


async def test_embedding_column_has_the_dimension_of_the_constant(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(VECTOR_TABLE_STORY)

    # Act: the type and its size, straight from the Postgres catalog.
    column_type = await test_database_session.scalar(
        text(
            "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
            "WHERE attrelid = 'public.knowledge_chunks'::regclass "
            "AND attname = 'embedding'"
        )
    )

    # Assert
    assert column_type == "vector(768)"
    assert EMBEDDING_DIMENSION == 768


@pytest.mark.parametrize("wrong_dimension", [767, 769])
async def test_chunk_rejects_an_embedding_with_a_wrong_dimension(
    test_database_session: AsyncSession, wrong_dimension: int
) -> None:
    allure.dynamic.story(VECTOR_TABLE_STORY)

    # Act and assert
    with pytest.raises(
        DBAPIError, match=f"expected 768 dimensions, not {wrong_dimension}"
    ):
        await _add_chunk(test_database_session, embedding=[0.5] * wrong_dimension)


async def test_chunk_is_rejected_when_it_has_the_authority_of_another_source(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: both ids exist, but they do not belong together.
    other_source = await add_new_knowledge_source(test_database_session)

    # Act and assert
    with pytest.raises(
        IntegrityError,
        match="fk_knowledge_chunks_knowledge_source_id_knowledge_sources",
    ):
        await _add_chunk(test_database_session, authority_id=other_source.authority_id)


async def test_chunk_is_rejected_when_its_source_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: an id that no `knowledge_sources` row has.
    with pytest.raises(
        IntegrityError,
        match="fk_knowledge_chunks_knowledge_source_id_knowledge_sources",
    ):
        await _add_chunk(test_database_session, knowledge_source_id=uuid4())


async def test_authority_of_a_source_cannot_change_while_it_has_chunks(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    knowledge_chunk = await _add_chunk(test_database_session)
    other_authority = await add_new_authority(test_database_session)

    # Act and assert: else the old chunks would keep the wrong authority.
    with pytest.raises(
        IntegrityError,
        match="fk_knowledge_chunks_knowledge_source_id_knowledge_sources",
    ):
        await test_database_session.execute(
            update(KnowledgeSource)
            .where(KnowledgeSource.id == knowledge_chunk.knowledge_source_id)
            .values(authority_id=other_authority.id)
        )


async def test_chunk_position_is_rejected_when_the_source_has_it_already(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    knowledge_source = await add_new_knowledge_source(test_database_session)
    await add_and_flush(test_database_session, build_knowledge_chunk(knowledge_source))

    # Act and assert
    with pytest.raises(
        IntegrityError, match="uq_knowledge_chunks_knowledge_source_id_chunk_position"
    ):
        await add_and_flush(
            test_database_session, build_knowledge_chunk(knowledge_source)
        )


async def test_delete_source_deletes_only_its_own_chunks(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: two sources with the same positions, which is allowed.
    first_source = await add_new_knowledge_source(test_database_session)
    second_source = await add_new_knowledge_source(test_database_session)
    for knowledge_source in (first_source, second_source):
        for chunk_position in range(2):
            await add_and_flush(
                test_database_session,
                build_knowledge_chunk(knowledge_source, chunk_position=chunk_position),
            )

    # Act
    await test_database_session.execute(
        delete(KnowledgeSource).where(KnowledgeSource.id == first_source.id)
    )

    # Assert
    remaining_source_ids = await test_database_session.scalars(
        select(KnowledgeChunk.knowledge_source_id)
    )
    assert list(remaining_source_ids) == [second_source.id, second_source.id]


async def test_delete_authority_is_refused_when_its_source_has_chunks(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    knowledge_chunk = await _add_chunk(test_database_session)

    # Act and assert: the source protects the authority. The chunks need no
    # foreign key of their own for this.
    with pytest.raises(
        IntegrityError, match="fk_knowledge_sources_authority_id_authorities"
    ):
        await test_database_session.execute(
            delete(Authority).where(Authority.id == knowledge_chunk.authority_id)
        )


async def test_foreign_key_of_chunks_covers_both_columns_with_cascade(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session,
        "fk_knowledge_chunks_knowledge_source_id_knowledge_sources",
    )

    # Assert
    assert foreign_key_definition == (
        "FOREIGN KEY (knowledge_source_id, authority_id) "
        "REFERENCES knowledge_sources(id, authority_id) ON DELETE CASCADE"
    )


async def test_update_chunk_is_refused(test_database_session: AsyncSession) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    await _add_chunk(test_database_session)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, update(KnowledgeChunk).values(content="Neuer Text")
    )

    # Assert
    stored_content = await test_database_session.scalar(select(KnowledgeChunk.content))
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert stored_content == "Ein erfundener Abschnitt."


async def test_cosine_distance_finds_the_nearest_of_three_embeddings(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RAG §6.1")

    # Arrange: the nearest direction has the longest arrow. A search by the
    # straight distance between the points would choose another chunk.
    knowledge_source = await add_new_knowledge_source(test_database_session)
    embeddings = {
        "weit": build_embedding(angle=2.0),
        "nah": build_embedding(angle=0.1, length=50.0),
        "mittel": build_embedding(angle=0.8),
    }
    for chunk_position, (content, embedding) in enumerate(embeddings.items()):
        await add_and_flush(
            test_database_session,
            build_knowledge_chunk(
                knowledge_source,
                chunk_position=chunk_position,
                content=content,
                embedding=embedding,
            ),
        )
    distance = KnowledgeChunk.embedding.op("<=>", return_type=Float())(
        build_embedding(angle=0.0)
    )

    # Act
    result = await test_database_session.execute(
        select(KnowledgeChunk.content, distance).order_by(distance)
    )
    found_contents, found_distances = zip(*result, strict=True)

    # Assert: the cosine distance is 1 minus the cosine of the angle.
    assert found_contents == ("nah", "mittel", "weit")
    assert found_distances == pytest.approx(
        [1 - cos(0.1), 1 - cos(0.8), 1 - cos(2.0)], abs=1e-6
    )


async def test_cosine_search_can_use_the_hnsw_index(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(VECTOR_TABLE_STORY)

    # Arrange: for a few rows, Postgres prefers to read the whole table. This
    # setting ends with the transaction of the test.
    await _add_chunk(test_database_session)
    await test_database_session.execute(text("SET LOCAL enable_seqscan = off"))
    query_embedding = str(build_embedding())

    # Act
    plan_lines = await test_database_session.scalars(
        text(
            "EXPLAIN SELECT id FROM public.knowledge_chunks "
            "ORDER BY embedding <=> CAST(:query_embedding AS vector) LIMIT 1"
        ),
        {"query_embedding": query_embedding},
    )

    # Assert: another operator class would not fit to `<=>`.
    assert "Index Scan using ix_knowledge_chunks_embedding" in "\n".join(plan_lines)


@pytest.mark.parametrize(
    ("search_text", "is_found"),
    [("Frist", True), ("Fristen", True), ("Kündigung", False)],
    ids=["other_form", "same_form", "other_word"],
)
async def test_full_text_search_finds_other_forms_of_a_german_word(
    test_database_session: AsyncSession, search_text: str, is_found: bool
) -> None:
    allure.dynamic.story("RAG §6.1")

    # Arrange
    await _add_chunk(
        test_database_session, content="Bitte beachten Sie die Fristen im Brief."
    )
    search_query = func.websearch_to_tsquery(text("'german'"), search_text)

    # Act
    found_ids = await test_database_session.scalars(
        select(KnowledgeChunk.id).where(
            KnowledgeChunk.content_search_vector.op("@@")(search_query)
        )
    )

    # Assert
    assert len(list(found_ids)) == int(is_found)


async def test_chunks_table_has_only_the_update_trigger(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "knowledge_chunks"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_update_on_knowledge_chunks "
        "BEFORE UPDATE ON public.knowledge_chunks "
        "FOR EACH ROW EXECUTE FUNCTION reject_update()",
    ]


async def test_chunks_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "knowledge_chunks"
    )

    # Assert
    assert index_definitions == EXPECTED_KNOWLEDGE_CHUNKS_INDEX_DEFINITIONS


async def test_chunks_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "knowledge_chunks"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_chunks_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(
        test_database_session, "knowledge_chunks"
    )

    # Assert
    assert database_check_names == read_model_check_names("knowledge_chunks")


def test_upgrade_revokes_chunks_rights_when_default_rights_are_open(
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
            read_table_rights(migrated_test_database_url, "public.knowledge_chunks")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


def test_downgrade_removes_chunks_and_upgrade_creates_them_again(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    def read_table_exists() -> bool:
        return asyncio.run(
            read_relation_exists(migrated_test_database_url, "public.knowledge_chunks")
        )

    # Act and assert
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    assert read_table_exists() is False

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert read_table_exists() is True
