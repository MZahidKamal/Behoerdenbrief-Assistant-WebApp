"""Integration tests: the seed of the two launch plans (T-204) on the TestDB.

The seed runs with every deployment. So it must never add a plan again that an
admin has renamed, changed or switched off, also when two deployments run at
the same time.
"""

import asyncio

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.command_line import DEFAULT_SEED_FILE_PATH, _seed_initial_data_with_new_engine
from app.core.database import create_database_engine, create_session_factory
from app.features.authorities.models import Authority
from app.features.billing import repository as billing_repository
from app.features.billing.constants import Currency, LimitScope
from app.features.billing.models import Plan, PlanPrice
from app.features.knowledge.models import KnowledgeSource
from app.initial_data_seed import (
    InitialData,
    InitialPaidPlan,
    InitialTrialPlan,
    load_initial_data,
    seed_initial_data_into_database,
)
from tests.factories.billing import build_plan, build_plan_price
from tests.support.database_rows import add_and_flush, count_rows

pytestmark = [allure.feature("billing")]

SEED_DATA_STORY = "DATA_MODEL §12"

# A waiting test must fail, never hang.
MAXIMUM_WAIT_SECONDS = 20


async def _run_seed(session: AsyncSession) -> int:
    return await seed_initial_data_into_database(
        session, load_initial_data(DEFAULT_SEED_FILE_PATH)
    )


async def _read_all_rows(
    session: AsyncSession, model: type[Plan | PlanPrice]
) -> list[dict[str, object]]:
    # Every column of every row, fresh from the database.
    rows = await session.execute(select(*model.__table__.columns).order_by(model.id))
    return [dict(row) for row in rows.mappings()]


async def _read_plan_names(session: AsyncSession) -> list[str]:
    return sorted(await session.scalars(select(Plan.display_name)))


async def test_seed_inserts_both_launch_plans_when_database_is_empty(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Act
    exit_code = await _run_seed(test_database_session)

    # Assert: the values of DATA_MODEL §12, typed here as the oracle.
    plans = {
        plan["display_name"]: plan
        for plan in await _read_all_rows(test_database_session, Plan)
    }
    generated_columns = {"id", "created_at", "updated_at"}
    values_by_name = {
        name: {key: plan[key] for key in plan.keys() - generated_columns}
        for name, plan in plans.items()
    }
    assert exit_code == 0
    assert values_by_name == {
        "Free trial": {
            "display_name": "Free trial",
            "plan_type": "trial",
            "trial_duration_days": 30,
            "transaction_limit": 5,
            "limit_scope": "total",
            "chat_message_limit_per_letter": 20,
            "stripe_product_id": None,
            "is_active": True,
        },
        "Monthly": {
            "display_name": "Monthly",
            "plan_type": "paid",
            "trial_duration_days": None,
            "transaction_limit": 15,
            "limit_scope": "total",
            "chat_message_limit_per_letter": 20,
            "stripe_product_id": None,
            "is_active": True,
        },
    }

    # Assert: only the paid plan has a price, and Stripe does not know it yet.
    [price] = await _read_all_rows(test_database_session, PlanPrice)
    assert {key: price[key] for key in price.keys() - {"id", "created_at"}} == {
        "plan_id": plans["Monthly"]["id"],
        "price_amount_cents": 499,
        "currency": "EUR",
        "stripe_price_id": None,
        "stripe_sync_status": "pending",
        "is_current": True,
    }


async def test_seed_saves_the_values_of_each_section_of_the_file(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange: the launch plans share many values, so a mix-up of the two
    # sections would not show. Here every value is different.
    initial_data = InitialData(
        authorities=[],
        trial_plan=InitialTrialPlan(
            display_name="Invented trial",
            trial_duration_days=14,
            transaction_limit=3,
            limit_scope=LimitScope.PER_AUTHORITY,
            chat_message_limit_per_letter=4,
            is_active=True,
        ),
        paid_plan=InitialPaidPlan(
            display_name="Invented paid plan",
            transaction_limit=7,
            limit_scope=LimitScope.TOTAL,
            chat_message_limit_per_letter=9,
            is_active=False,
            price_amount_cents=650,
            currency=Currency.EUR,
        ),
    )

    # Act
    await seed_initial_data_into_database(test_database_session, initial_data)

    # Assert
    rows = await test_database_session.execute(
        select(
            Plan.plan_type,
            Plan.display_name,
            Plan.trial_duration_days,
            Plan.transaction_limit,
            Plan.limit_scope,
            Plan.chat_message_limit_per_letter,
            Plan.is_active,
        )
    )
    amounts = await test_database_session.scalars(select(PlanPrice.price_amount_cents))
    assert {tuple(row) for row in rows} == {
        ("trial", "Invented trial", 14, 3, "per_authority", 4, True),
        ("paid", "Invented paid plan", None, 7, "total", 9, False),
    }
    assert amounts.all() == [650]


async def test_second_seed_run_changes_no_plan_and_no_price(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange
    await _run_seed(test_database_session)
    plans_before = await _read_all_rows(test_database_session, Plan)
    prices_before = await _read_all_rows(test_database_session, PlanPrice)

    # Act
    exit_code = await _run_seed(test_database_session)

    # Assert: the same ids, values and `updated_at`.
    assert exit_code == 0
    assert len(plans_before) == 2
    assert await _read_all_rows(test_database_session, Plan) == plans_before
    assert await _read_all_rows(test_database_session, PlanPrice) == prices_before


async def test_seed_adds_no_plan_when_admin_has_renamed_both(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange: the first deployment, and then an admin renames both plans.
    await _run_seed(test_database_session)
    for old_name, new_name in (("Free trial", "Try it"), ("Monthly", "Standard")):
        await test_database_session.execute(
            update(Plan)
            .where(Plan.display_name == old_name)
            .values(display_name=new_name)
        )
    await test_database_session.commit()
    capsys.readouterr()

    # Act: the next deployment.
    exit_code = await _run_seed(test_database_session)

    # Assert: no second plan with the old price, and the output has the names
    # that the plans have now.
    assert exit_code == 0
    assert await _read_plan_names(test_database_session) == ["Standard", "Try it"]
    assert await count_rows(test_database_session, PlanPrice) == 1
    assert capsys.readouterr().out.endswith(
        "Plans inserted (0): -\nPlans kept as they are (2): Try it, Standard\n"
    )


@pytest.mark.parametrize("plan_type", ["trial", "paid"])
async def test_seed_adds_no_plan_when_admin_has_deactivated_it(
    test_database_session: AsyncSession, plan_type: str
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange
    await _run_seed(test_database_session)
    await test_database_session.execute(
        update(Plan).where(Plan.plan_type == plan_type).values(is_active=False)
    )
    await test_database_session.commit()

    # Act
    exit_code = await _run_seed(test_database_session)

    # Assert: the plan stays switched off, and no new one takes its place.
    rows = await test_database_session.execute(select(Plan.plan_type, Plan.is_active))
    assert exit_code == 0
    assert {tuple(row) for row in rows} == {
        ("trial", plan_type != "trial"),
        ("paid", plan_type != "paid"),
    }
    assert await count_rows(test_database_session, Plan) == 2


@pytest.mark.parametrize(
    ("existing_type", "expected_names", "expected_price_count"),
    [
        ("trial", ["Invented plan", "Monthly"], 1),
        ("paid", ["Free trial", "Invented plan"], 0),
    ],
)
async def test_seed_inserts_only_the_plan_whose_type_is_missing(
    test_database_session: AsyncSession,
    existing_type: str,
    expected_names: list[str],
    expected_price_count: int,
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange
    await add_and_flush(test_database_session, build_plan(existing_type))
    await test_database_session.commit()

    # Act
    exit_code = await _run_seed(test_database_session)

    # Assert: a price comes only with its new plan.
    assert exit_code == 0
    assert await _read_plan_names(test_database_session) == expected_names
    assert await count_rows(test_database_session, PlanPrice) == expected_price_count


async def test_seed_keeps_a_changed_price(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("AD-11")

    # Arrange: an admin has replaced the price of the seed.
    await _run_seed(test_database_session)
    await test_database_session.execute(update(PlanPrice).values(is_current=False))
    plan_id = (
        await test_database_session.scalars(
            select(Plan.id).where(Plan.plan_type == "paid")
        )
    ).one()
    await add_and_flush(
        test_database_session, build_plan_price(plan_id, price_amount_cents=799)
    )
    await test_database_session.commit()
    prices_before = await _read_all_rows(test_database_session, PlanPrice)

    # Act
    await _run_seed(test_database_session)

    # Assert
    assert len(prices_before) == 2
    assert await _read_all_rows(test_database_session, PlanPrice) == prices_before


async def test_failed_seed_saves_nothing_at_all(
    test_database_session: AsyncSession,
    migrated_test_database_url: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange: the last step fails, after the authorities and both plans.
    async def fail_to_create_price(*_: object, **__: object) -> None:
        raise RuntimeError("invented failure")

    monkeypatch.setattr(
        billing_repository, "create_current_plan_price", fail_to_create_price
    )

    # Act
    with pytest.raises(RuntimeError, match="invented failure"):
        await _seed_initial_data_with_new_engine(
            migrated_test_database_url, load_initial_data(DEFAULT_SEED_FILE_PATH)
        )

    # Assert: a paid plan without its price would be the worst half.
    assert await count_rows(test_database_session, Authority) == 0
    assert await count_rows(test_database_session, KnowledgeSource) == 0
    assert await count_rows(test_database_session, Plan) == 0
    assert await count_rows(test_database_session, PlanPrice) == 0


async def _count_waiting_seeds(session: AsyncSession) -> int:
    waiting_count = await session.execute(
        text(
            "SELECT count(*) FROM pg_locks "
            "JOIN pg_database ON pg_database.oid = pg_locks.database "
            "WHERE pg_database.datname = current_database() "
            "AND pg_locks.locktype = 'advisory' AND NOT pg_locks.granted"
        )
    )
    return int(waiting_count.scalar_one())


async def test_two_seeds_at_the_same_time_give_only_one_paid_plan(
    test_database_session: AsyncSession,
    migrated_test_database_url: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange: everything exists except the paid plan. So no unique rule makes
    # the second seed wait, only the lock can do it.
    initial_data = load_initial_data(DEFAULT_SEED_FILE_PATH)
    for authority in initial_data.authorities:
        await add_and_flush(
            test_database_session,
            Authority(**authority.model_dump(exclude={"seed_key"})),
        )
    await add_and_flush(test_database_session, build_plan("trial"))
    await test_database_session.commit()

    engine = create_database_engine(migrated_test_database_url)
    create_session = create_session_factory(engine)
    try:
        async with (
            asyncio.timeout(MAXIMUM_WAIT_SECONDS),
            create_session() as first_session,
            create_session() as second_session,
        ):
            # The first seed has inserted its rows and stops before its commit.
            first_is_at_commit, first_may_commit = asyncio.Event(), asyncio.Event()
            commit_first_session = first_session.commit

            async def commit_later() -> None:
                first_is_at_commit.set()
                await first_may_commit.wait()
                await commit_first_session()

            monkeypatch.setattr(first_session, "commit", commit_later)
            first_seed = asyncio.create_task(_run_seed(first_session))
            await first_is_at_commit.wait()

            # Act: the second seed starts now. It waits for the lock; without
            # a lock it would run to its end.
            second_seed = asyncio.create_task(_run_seed(second_session))
            while not second_seed.done():
                if await _count_waiting_seeds(test_database_session) == 1:
                    break
                await asyncio.sleep(0.02)
            second_has_waited = not second_seed.done()
            first_may_commit.set()
            exit_codes = await asyncio.gather(first_seed, second_seed)
    finally:
        await engine.dispose()

    # Assert
    assert await _read_plan_names(test_database_session) == ["Invented plan", "Monthly"]
    assert await count_rows(test_database_session, PlanPrice) == 1
    # No unique rule holds the titles of the text blocks either.
    assert await count_rows(test_database_session, KnowledgeSource) == len(
        initial_data.web_pages
    ) + len(initial_data.text_blocks)
    assert list(exit_codes) == [0, 0]
    assert second_has_waited is True
