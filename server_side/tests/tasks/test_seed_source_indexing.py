"""The sources of the seed file go through the real indexing (T-192, RAG §3.2).

The vectors come from a fake, so they say nothing about the meaning. Only the
full-text part of the search can show here that a question finds its text.
"""

import asyncio
from datetime import UTC, datetime
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.command_line import DEFAULT_SEED_FILE_PATH
from app.features.authorities.models import Authority
from app.features.knowledge.models import KnowledgeChunk, KnowledgeSource
from app.features.knowledge.repository import SearchScope, find_chunks_with_words
from app.initial_data_seed import load_initial_data, seed_initial_data_into_database
from app.integrations.crawler.base import CrawledDocument, CrawledDocumentKind
from tests.support.knowledge_ingestion import (
    install_ingestion_world,
    read_indexing,
    run_indexing,
)
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("knowledge"), allure.story("RAG §3.2")]

LAW_PAGE_ADDRESS = "https://www.gesetze-im-internet.de/sgg/__84.html"
# A short form of the real page: its frame, its old charset and one paragraph.
# The text of a law is free of copyright (§ 5 UrhG).
LAW_PAGE_CONTENT = (
    '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="de"><head>'
    "<title>§ 84 SGG - Einzelnorm</title></head><body>"
    "<div id=\"blaettern_zurueck\"><a href='__83.html'>zurück</a></div>"
    '<div class="jnheader"><a href="index.html">Nichtamtliches '
    "Inhaltsverzeichnis</a><h1>Sozialgerichtsgesetz (SGG)<br />"
    '<span class="jnenbez">§ 84</span></h1></div>'
    '<div class="jnhtml"><div class="jurAbsatz">(1) Der Widerspruch ist binnen '
    "eines Monats, nachdem der Verwaltungsakt dem Beschwerten bekanntgegeben "
    "worden ist, schriftlich oder zur Niederschrift bei der Stelle einzureichen, "
    "die den Verwaltungsakt erlassen hat. Die Frist beträgt bei Bekanntgabe im "
    "Ausland drei Monate.</div></div>"
    '<ul class="footerul"><li><a href="../impressum.html">Impressum</a></li></ul>'
    "</body></html>"
).encode("iso-8859-1")


def _seed_database(database_url: SecretStr) -> None:
    async def run_seed(session: AsyncSession) -> int:
        return await seed_initial_data_into_database(
            session, load_initial_data(DEFAULT_SEED_FILE_PATH)
        )

    assert asyncio.run(use_own_session(database_url, run_seed)) == 0


def _read_text_source_ids(
    database_url: SecretStr, authority_name: str
) -> dict[UUID, str]:
    async def read_ids(session: AsyncSession) -> dict[UUID, str]:
        rows = await session.execute(
            select(KnowledgeSource.id, KnowledgeSource.title)
            .join(Authority, Authority.id == KnowledgeSource.authority_id)
            .where(
                Authority.display_name == authority_name,
                KnowledgeSource.source_type == "text",
            )
        )
        return {source_id: title for source_id, title in rows}

    return asyncio.run(use_own_session(database_url, read_ids))


def _find_first_titles(
    database_url: SecretStr, source: KnowledgeSource, question: str
) -> set[str]:
    # The titles of the first three chunks. An answer gets six of them and the
    # chat tool four. Rank 1 needs real vectors: "Bescheid" is in many texts.
    async def find_titles(session: AsyncSession) -> set[str]:
        assert source.embedding_model is not None
        chunk_ids = await find_chunks_with_words(
            session,
            SearchScope(
                authority_id=source.authority_id,
                embedding_model_name=source.embedding_model,
                oldest_web_page_time=datetime(2000, 1, 1, tzinfo=UTC),
            ),
            search_query=question,
            limit=3,
        )
        titles = await session.scalars(
            select(KnowledgeSource.title)
            .join(
                KnowledgeChunk,
                KnowledgeChunk.knowledge_source_id == KnowledgeSource.id,
            )
            .where(KnowledgeChunk.id.in_(chunk_ids))
        )
        return set(titles)

    return asyncio.run(use_own_session(database_url, find_titles))


@pytest.mark.parametrize(
    ("authority_name", "titles_by_question"),
    [
        (
            "Techniker Krankenkasse (TK)",
            {
                "Wann muss ich die Krankmeldung für Krankengeld abgeben?": (
                    "Krankenkasse: Krankengeld und Krankmeldung"
                ),
                "Wie viele Wochen bekomme ich Krankengeld?": (
                    "Krankenkasse: Krankengeld und Krankmeldung"
                ),
                "Sind mein Ehegatte und meine Kinder in der Familienversicherung?": (
                    "Krankenkasse: Familienversicherung und freiwillige Versicherung"
                ),
                "Wie lege ich Widerspruch gegen den Bescheid ein?": (
                    "Krankenkasse: Bescheid und Widerspruch"
                ),
            },
        ),
        (
            "Jobcenter",
            {
                "Was passiert, wenn ich einen Termin versäume?": (
                    "Jobcenter: Einladung und versäumte Termine"
                ),
                "Warum bekomme ich eine Anhörung wegen einer Pflichtverletzung?": (
                    "Jobcenter: Anhörung und Kürzung bei Pflichtverletzung"
                ),
                "Was bedeutet vorläufiger Bescheid?": (
                    "Jobcenter: Unterlagen und vorläufiger Bescheid"
                ),
            },
        ),
        (
            "Agentur für Arbeit",
            {
                "Wann muss ich mich arbeitsuchend melden?": (
                    "Agentur für Arbeit: arbeitsuchend und arbeitslos melden"
                ),
                "Warum habe ich eine Sperrzeit bekommen?": (
                    "Agentur für Arbeit: Termine und Sperrzeit"
                ),
                "Wann erlischt der Anspruch nach mehreren Sperrzeiten?": (
                    "Agentur für Arbeit: Termine und Sperrzeit"
                ),
                "Welche Frist hat der Widerspruch?": (
                    "Agentur für Arbeit: Bescheid und Widerspruch"
                ),
            },
        ),
        (
            "Wohngeldstelle",
            {
                "Welche Nachweise brauche ich für den Antrag auf Wohngeld?": (
                    "Wohngeld: Antrag und Nachweise"
                ),
                "Muss ich eine Änderung der Miete mitteilen?": (
                    "Wohngeld: Änderungen mitteilen"
                ),
                "Welche Frist hat der Widerspruch?": (
                    "Wohngeld: Bescheid und Widerspruch"
                ),
            },
        ),
        (
            "Wohnungsamt",
            {
                "Wie beantrage ich einen Wohnberechtigungsschein?": (
                    "Wohnungsamt: Wohnberechtigungsschein beantragen"
                ),
                "Was kann ich gegen die Ablehnung mit einem Widerspruch tun?": (
                    "Wohnungsamt: Ablehnung und Widerspruch"
                ),
            },
        ),
        (
            "Familienkasse",
            {
                "Bis wann kann ich Kindergeld beantragen?": (
                    "Familienkasse: Kindergeld beantragen"
                ),
                "Bekomme ich in den ersten drei Monaten Kindergeld?": (
                    "Familienkasse: Kindergeld beantragen"
                ),
                "Wer bekommt den Kinderzuschlag?": "Familienkasse: Kinderzuschlag",
                "Einspruch oder Widerspruch: was ist richtig?": (
                    "Familienkasse: Einspruch und Widerspruch"
                ),
            },
        ),
    ],
)
def test_questions_find_the_indexed_text_blocks_of_their_authority(
    worker_runtime_on_test_database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
    authority_name: str,
    titles_by_question: dict[str, str],
) -> None:
    # Arrange
    world = install_ingestion_world(monkeypatch, worker_runtime_on_test_database)
    _seed_database(world.database_url)
    titles_by_source_id = _read_text_source_ids(world.database_url, authority_name)

    # Act
    for source_id in titles_by_source_id:
        assert run_indexing(source_id) is True

    # Assert: every text is indexed.
    indexings = [read_indexing(world, source_id) for source_id in titles_by_source_id]
    assert 2 <= len(indexings) <= 4
    assert [indexing.status for indexing in indexings] == [("indexed", None)] * len(
        indexings
    )
    assert all(len(indexing.chunks) >= 2 for indexing in indexings)

    # Assert: the words of each question find the right text.
    source = indexings[0].source
    assert source is not None
    missed_titles = {
        question: expected_title
        for question, expected_title in titles_by_question.items()
        if expected_title
        not in _find_first_titles(world.database_url, source, question)
    }
    assert missed_titles == {}


def test_seeded_law_page_becomes_indexed_from_a_saved_answer(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange: four authorities need this section, each has its own source.
    world = install_ingestion_world(monkeypatch, worker_runtime_on_test_database)
    _seed_database(world.database_url)
    world.crawl_results[LAW_PAGE_ADDRESS] = [
        CrawledDocument(
            kind=CrawledDocumentKind.HTML,
            requested_address=LAW_PAGE_ADDRESS,
            final_address=LAW_PAGE_ADDRESS,
            content=LAW_PAGE_CONTENT,
            charset=None,
        )
    ]

    async def read_source_ids(session: AsyncSession) -> list[UUID]:
        source_ids = await session.scalars(
            select(KnowledgeSource.id).where(
                KnowledgeSource.source_url == LAW_PAGE_ADDRESS
            )
        )
        return list(source_ids)

    source_ids = asyncio.run(use_own_session(world.database_url, read_source_ids))

    # Act
    are_indexed = [run_indexing(source_id) for source_id in source_ids]

    # Assert: the law is saved with its umlauts, the menus are not.
    assert are_indexed == [True] * 4
    for source_id in source_ids:
        indexing = read_indexing(world, source_id)
        content = "\n".join(chunk.content for chunk in indexing.chunks)
        assert indexing.status == ("indexed", None)
        assert "Die Frist beträgt bei Bekanntgabe im Ausland drei Monate." in content
        assert "Impressum" not in content
