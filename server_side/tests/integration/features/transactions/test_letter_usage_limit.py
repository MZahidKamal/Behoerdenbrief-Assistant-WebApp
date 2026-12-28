"""Integration tests: the AI work of one letter is counted in units (T-466).

The rule is one statement in Postgres, so only a real database can test it.
"""

from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.letter_usage_limit import LetterUsageLimit
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.service import (
    is_usage_limit_of_letter_reached,
    is_usage_limit_reached,
)
from tests.factories.transactions import build_token_usage, build_transaction
from tests.support.database_rows import (
    add_and_flush,
    add_new_letter,
    add_new_transaction,
)

pytestmark = [allure.feature("transactions")]

USAGE_STORY = "MEMORY D-346 (usage limit)"
ASSUMED_UNITS = 1_000

# The operation, the input tokens, the output tokens and whether both are complete.
type UsageRow = tuple[TokenUsageOperationType, int, int, bool]

EXPLANATION = TokenUsageOperationType.EXPLANATION
CHAT_ANSWER = TokenUsageOperationType.CHAT_ANSWER
RETRIEVAL_QUERY = TokenUsageOperationType.RETRIEVAL_QUERY
STEPS_OF_A_LETTER = [
    operation_type
    for operation_type in TokenUsageOperationType
    if operation_type
    not in {
        TokenUsageOperationType.KNOWLEDGE_INGESTION,
        TokenUsageOperationType.MCP_QUERY,
    }
]


def _build_limit(max_units: int) -> LetterUsageLimit:
    return LetterUsageLimit(
        max_units=max_units, assumed_units_per_unclear_call=ASSUMED_UNITS
    )


async def _save_usage_rows(
    session: AsyncSession, transaction_id: UUID, rows: list[UsageRow]
) -> None:
    for operation_type, input_tokens, output_tokens, is_complete in rows:
        session.add(
            build_token_usage(
                transaction_id,
                operation_type,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                token_counts_complete=is_complete,
            )
        )
    await session.flush()


@pytest.mark.parametrize(
    ("rows", "units"),
    [
        pytest.param([(EXPLANATION, 10, 3, True)], 25, id="output-counts-five-times"),
        pytest.param(
            [(operation_type, 10, 0, True) for operation_type in STEPS_OF_A_LETTER],
            80,
            id="every-step-counts",
        ),
        pytest.param(
            [(CHAT_ANSWER, 0, 0, False)], ASSUMED_UNITS, id="unclear-call-is-assumed"
        ),
        pytest.param(
            [(CHAT_ANSWER, 5, 1, False)], ASSUMED_UNITS, id="unclear-call-with-less"
        ),
        pytest.param(
            [(CHAT_ANSWER, 500, 101, False)], 1_005, id="unclear-call-with-more"
        ),
        pytest.param(
            [(CHAT_ANSWER, 0, 0, False), (EXPLANATION, 1, 1, True)],
            ASSUMED_UNITS + 6,
            id="each-row-on-its-own",
        ),
        pytest.param([(RETRIEVAL_QUERY, 7, 0, False)], 7, id="search-is-never-assumed"),
        pytest.param(
            [(CHAT_ANSWER, 0, 0, True)] * 50 + [(EXPLANATION, 1, 0, True)],
            1,
            id="outage-that-costs-nothing",
        ),
        pytest.param(
            [(CHAT_ANSWER, 2_000_000_000, 2_000_000_000, True)] * 2,
            24_000_000_000,
            id="numbers-larger-than-the-column",
        ),
    ],
)
async def test_limit_is_reached_exactly_at_the_used_units(
    rows: list[UsageRow], units: int, test_database_session: AsyncSession
) -> None:
    allure.dynamic.story(USAGE_STORY)
    transaction = await add_new_transaction(test_database_session)
    await _save_usage_rows(test_database_session, transaction.id, rows)

    # Act: one unit above, at and below what is used.
    results = [
        await is_usage_limit_reached(
            test_database_session, transaction.id, _build_limit(max_units)
        )
        for max_units in (units - 1, units, units + 1)
    ]

    assert results == [True, True, False]


async def test_letter_without_any_call_has_not_reached_the_limit(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    transaction = await add_new_transaction(test_database_session)

    is_reached = await is_usage_limit_reached(
        test_database_session, transaction.id, _build_limit(1)
    )

    assert is_reached is False


async def test_rows_of_another_transaction_do_not_count(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(USAGE_STORY)
    transaction = await add_new_transaction(test_database_session)
    other_transaction = await add_new_transaction(test_database_session)
    await _save_usage_rows(
        test_database_session, other_transaction.id, [(EXPLANATION, 10, 0, True)]
    )

    is_reached = await is_usage_limit_reached(
        test_database_session, transaction.id, _build_limit(10)
    )

    assert is_reached is False


async def test_limit_of_a_letter_counts_only_for_its_own_user(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §2.3")

    # Arrange: two letters, and only the first one has used something.
    session = test_database_session
    used_letter = await add_new_letter(session)
    other_letter = await add_new_letter(session)
    for letter, input_tokens in ((used_letter, 10), (other_letter, 9)):
        transaction = build_transaction(letter.user_id)
        transaction.letter_id = letter.id
        await add_and_flush(session, transaction)
        await _save_usage_rows(
            session, transaction.id, [(EXPLANATION, input_tokens, 0, True)]
        )

    async def is_reached(user_id: UUID, letter_id: UUID) -> bool:
        return await is_usage_limit_of_letter_reached(
            session,
            user_id=user_id,
            letter_id=letter_id,
            letter_usage_limit=_build_limit(10),
        )

    # Act and assert: at the limit, one below, another user, an unknown letter.
    assert await is_reached(used_letter.user_id, used_letter.id) is True
    assert await is_reached(other_letter.user_id, other_letter.id) is False
    assert await is_reached(other_letter.user_id, used_letter.id) is False
    assert await is_reached(used_letter.user_id, uuid4()) is False
