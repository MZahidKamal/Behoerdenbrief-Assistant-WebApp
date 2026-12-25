"""Integration tests: the shared background work on a real letter (DATA_MODEL §11).

The functions of `app/core/background_work.py` change only the status, the
start count and the error code. The CHECK constraints of `letters` must never
stop them, or a letter could stay in `processing` for ever.
"""

from typing import NamedTuple
from uuid import UUID

import allure
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import (
    MAXIMUM_WORK_STARTS,
    BackgroundWorkKind,
    claim_background_work,
    do_background_work,
    mark_background_work_failed,
)
from app.features.letters.constants import LetterErrorCode, LetterProcessingStep
from app.features.letters.models import Letter
from tests.factories.letters import INVENTED_ENCRYPTED_VALUE
from tests.support.database_rows import add_new_authority, add_new_letter

pytestmark = [allure.feature("letters")]

STATUS_STORY = "DATA_MODEL §11"

# How the later task `process_letter` describes this table.
LETTER_WORK_KIND = BackgroundWorkKind(
    name="letter_processing",
    id_column=Letter.id,
    status_column=Letter.processing_status,
    start_count_column=Letter.work_start_count,
    updated_at_column=Letter.updated_at,
    error_code_column=Letter.error_code,
    error_codes=frozenset(LetterErrorCode),
)


class _LetterState(NamedTuple):
    status: str
    step: str | None
    error_code: str | None
    start_count: int


async def _read_state(session: AsyncSession, letter_id: UUID) -> _LetterState:
    # The shared functions write past the loaded object, so the test reads the
    # columns from the database.
    result = await session.execute(
        select(
            Letter.processing_status,
            Letter.processing_step,
            Letter.error_code,
            Letter.work_start_count,
        ).where(Letter.id == letter_id)
    )
    return _LetterState(*result.one())


async def _set_values(
    session: AsyncSession, letter_id: UUID, **column_values: object
) -> None:
    await session.execute(
        update(Letter)
        .where(Letter.id == letter_id)
        .values(column_values)
        .execution_options(synchronize_session=False)
    )


async def _read_letter_like_the_ai(session: AsyncSession, letter_id: UUID) -> None:
    # The work of a run that ends well. It leaves its last step in the row.
    authority = await add_new_authority(session)
    await _set_values(
        session,
        letter_id,
        authority_id=authority.id,
        recognised_authority_id=authority.id,
        authority_recognition_confidence="high",
        extracted_text_encrypted=INVENTED_ENCRYPTED_VALUE,
        processing_step=LetterProcessingStep.ANALYSING,
    )


async def test_queued_letter_becomes_processing_and_then_ready(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(STATUS_STORY)

    # Arrange
    letter = await add_new_letter(test_database_session)

    # Act
    is_claimed = await claim_background_work(
        test_database_session, LETTER_WORK_KIND, letter.id
    )
    claimed_state = await _read_state(test_database_session, letter.id)
    await do_background_work(
        test_database_session, LETTER_WORK_KIND, letter.id, _read_letter_like_the_ai
    )

    # Assert
    assert is_claimed is True
    assert claimed_state == _LetterState("processing", None, None, 1)
    assert await _read_state(test_database_session, letter.id) == _LetterState(
        "ready", "analysing", None, 1
    )


@pytest.mark.parametrize("processing_step", [None, *LetterProcessingStep])
async def test_processing_letter_becomes_failed_in_every_step(
    test_database_session: AsyncSession, processing_step: LetterProcessingStep | None
) -> None:
    allure.dynamic.story(STATUS_STORY)

    # Arrange
    letter = await add_new_letter(
        test_database_session,
        processing_status="processing",
        processing_step=processing_step,
        work_start_count=4,
    )

    # Act: the shared function does not clear the step.
    is_marked = await mark_background_work_failed(
        test_database_session, LETTER_WORK_KIND, letter.id, "llm_unavailable"
    )

    # Assert
    assert is_marked is True
    assert await _read_state(test_database_session, letter.id) == _LetterState(
        "failed", processing_step, "llm_unavailable", 4
    )


async def test_queued_letter_becomes_failed(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(STATUS_STORY)

    # Arrange
    letter = await add_new_letter(test_database_session)

    # Act
    await mark_background_work_failed(
        test_database_session, LETTER_WORK_KIND, letter.id, "internal_error"
    )

    # Assert
    assert await _read_state(test_database_session, letter.id) == _LetterState(
        "failed", None, "internal_error", 0
    )


async def test_letter_fails_with_internal_error_after_too_many_starts(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(STATUS_STORY)

    # Arrange: every start before has crashed in the same step.
    letter = await add_new_letter(
        test_database_session,
        processing_status="processing",
        processing_step="reading",
        work_start_count=MAXIMUM_WORK_STARTS,
    )

    # Act
    is_claimed = await claim_background_work(
        test_database_session, LETTER_WORK_KIND, letter.id
    )

    # Assert
    assert is_claimed is False
    assert await _read_state(test_database_session, letter.id) == _LetterState(
        "failed", "reading", "internal_error", MAXIMUM_WORK_STARTS
    )


async def test_failed_letter_is_retried_and_becomes_ready(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §4.5")

    # Arrange
    letter = await add_new_letter(
        test_database_session,
        processing_status="failed",
        processing_step="reading",
        error_code="llm_unavailable",
        work_start_count=4,
    )

    # Act: what the retry of the user sets, and then a new run.
    await _set_values(
        test_database_session,
        letter.id,
        processing_status="queued",
        error_code=None,
        work_start_count=0,
    )
    await claim_background_work(test_database_session, LETTER_WORK_KIND, letter.id)
    await do_background_work(
        test_database_session, LETTER_WORK_KIND, letter.id, _read_letter_like_the_ai
    )

    # Assert
    assert await _read_state(test_database_session, letter.id) == _LetterState(
        "ready", "analysing", None, 1
    )


@pytest.mark.parametrize(
    ("processing_status", "error_code"),
    [("ready", None), ("failed", "authority_not_supported")],
    ids=["ready", "authority_not_supported"],
)
async def test_letter_is_processed_again_after_authority_change(
    test_database_session: AsyncSession, processing_status: str, error_code: str | None
) -> None:
    allure.dynamic.story("E-09")

    # Arrange: the text was read before, also when no authority was found.
    letter = await add_new_letter(
        test_database_session,
        processing_status=processing_status,
        error_code=error_code,
        extracted_text_encrypted=INVENTED_ENCRYPTED_VALUE,
    )
    new_authority = await add_new_authority(test_database_session)

    async def explain_again(session: AsyncSession, letter_id: UUID) -> None:
        await _set_values(session, letter_id, reply_needed=True)

    # Act: what the change of the user sets, and then a new run.
    await _set_values(
        test_database_session,
        letter.id,
        authority_id=new_authority.id,
        processing_status="processing",
        processing_step="analysing",
        error_code=None,
        work_start_count=0,
    )
    await claim_background_work(test_database_session, LETTER_WORK_KIND, letter.id)
    await do_background_work(
        test_database_session, LETTER_WORK_KIND, letter.id, explain_again
    )

    # Assert
    assert await _read_state(test_database_session, letter.id) == _LetterState(
        "ready", "analysing", None, 1
    )


@pytest.mark.parametrize("error_code", list(LetterErrorCode))
async def test_letter_stores_every_code_of_a_final_failure(
    test_database_session: AsyncSession, error_code: LetterErrorCode
) -> None:
    allure.dynamic.story("API_DESIGN §3.4")

    # Arrange: an error with this code, as the later task raises it.
    letter = await add_new_letter(test_database_session, processing_status="processing")
    error = RuntimeError("invented")
    error.code = error_code  # type: ignore[attr-defined]  # an invented error

    # Act
    await mark_background_work_failed(
        test_database_session,
        LETTER_WORK_KIND,
        letter.id,
        LETTER_WORK_KIND.get_error_code(error),
    )

    # Assert
    state = await _read_state(test_database_session, letter.id)
    assert state.error_code == error_code
