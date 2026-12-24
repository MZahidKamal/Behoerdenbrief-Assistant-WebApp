"""Integration tests of the `knowledge` repository (MEMORY D-201)."""

import allure
import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge import repository
from app.features.knowledge.constants import KnowledgeSourceType
from tests.factories.authorities import build_authority

pytestmark = [allure.feature("knowledge")]

SOURCES_STORY = "DATA_MODEL §3.3"


async def test_create_source_raises_integrity_error_for_untrimmed_title(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: a space at the start breaks the CHECK `title_trimmed`, not the
    # unique address index, so the error must not become `None`.
    authority = build_authority()
    test_database_session.add(authority)
    await test_database_session.flush()

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_knowledge_sources_title_trimmed"):
        await repository.create_source(
            test_database_session,
            authority_id=authority.id,
            source_type=KnowledgeSourceType.TEXT,
            title=" Titel",
            source_url=None,
            text_content="Ein Text.",
        )
