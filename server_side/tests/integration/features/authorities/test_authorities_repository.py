"""Integration tests of the `authorities` repository (MEMORY D-201)."""

from uuid import uuid4

import allure
import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities import repository

pytestmark = [allure.feature("authorities")]

CREATE_STORY = "DATA_MODEL §3.2"
UPDATE_STORY = "DATA_MODEL §3.2"


async def test_create_authority_raises_integrity_error_for_untrimmed_name(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(CREATE_STORY)

    # Arrange: a space at the start breaks the CHECK `display_name_trimmed`,
    # not the unique name index, so the error must not become `None`.
    display_name = f" Amt {uuid4().hex}"

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_authorities_display_name_trimmed"):
        await repository.create_authority(
            test_database_session,
            display_name=display_name,
            description=None,
            alternative_names=[],
            is_active=True,
        )


async def test_update_authority_raises_integrity_error_for_untrimmed_name(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(UPDATE_STORY)

    # Arrange: a space at the start breaks the CHECK `display_name_trimmed`,
    # not the unique name index, so the error must not become `None`.
    authority = await repository.create_authority(
        test_database_session,
        display_name=f"Amt {uuid4().hex}",
        description=None,
        alternative_names=[],
        is_active=True,
    )
    assert authority is not None

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_authorities_display_name_trimmed"):
        await repository.update_authority(
            test_database_session,
            authority=authority,
            changed_values={"display_name": f" Amt {uuid4().hex}"},
        )
