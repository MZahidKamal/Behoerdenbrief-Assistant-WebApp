"""API tests: `PATCH /api/v1/me` starts the free trial (T-205).

The real app runs with the TestDB, the test clock at `NOW` and a fake key
server. Every address and email is invented.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.billing import repository as billing_repository
from app.features.billing.constants import PlanType
from app.features.billing.models import Subscription
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from tests.factories.billing import build_plan
from tests.factories.users import build_user
from tests.support.authenticated_requests import NOW
from tests.support.database_rows import save_and_commit_rows
from tests.support.knowledge_requests import wait_until_a_statement_waits
from tests.support.own_account_requests import (
    request_own_account_change,
    save_encrypted_user_for_application,
)

pytestmark = [allure.feature("billing")]

TRIAL_START_STORY = "DATA_MODEL §5"
NEW_ADDRESS_BODY: dict[str, object] = {
    "address_line": "Musterstraße 1",
    "postal_code": "60311",
    "city": "Frankfurt am Main",
}


async def _save_verified_account(
    application: FastAPI, engine: AsyncEngine, **column_values: object
) -> UUID:
    user_id = await save_encrypted_user_for_application(
        application, engine, AccountStatus.VERIFIED, "trial-start"
    )
    if column_values:
        async with create_session_factory(engine)() as session:
            await session.execute(
                update(User).where(User.id == user_id).values(**column_values)
            )
            await session.commit()
    return user_id


async def _read_trials(
    engine: AsyncEngine, user_id: UUID
) -> list[tuple[str, datetime, datetime]]:
    async with create_session_factory(engine)() as session:
        subscriptions = await session.scalars(
            select(Subscription).where(Subscription.user_id == user_id)
        )
        return [
            (
                subscription.subscription_status,
                subscription.current_period_start,
                subscription.current_period_end,
            )
            for subscription in subscriptions
        ]


async def _read_account_status(engine: AsyncEngine, user_id: UUID) -> str | None:
    async with create_session_factory(engine)() as session:
        account_status: str | None = await session.scalar(
            select(User.account_status).where(User.id == user_id)
        )
        return account_status


async def test_first_completion_saves_the_trial_and_the_profile(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange
    await save_and_commit_rows(test_database_engine, build_plan(PlanType.TRIAL))
    user_id = await _save_verified_account(
        access_level_application, test_database_engine
    )

    # Act: the second request changes only the address.
    first_response = await request_own_account_change(
        access_level_client, signing_key, user_id, NEW_ADDRESS_BODY
    )
    second_response = await request_own_account_change(
        access_level_client, signing_key, user_id, NEW_ADDRESS_BODY
    )

    # Assert
    assert first_response.status_code == 200
    assert first_response.json().get("account_status") == "active"
    assert first_response.json().get("is_read_only") is False
    assert second_response.status_code == 200
    assert second_response.json().get("is_read_only") is False
    assert await _read_trials(test_database_engine, user_id) == [
        ("trialing", NOW, NOW + timedelta(days=14))
    ]


async def test_completion_succeeds_without_an_active_trial_plan(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange: no plan at all.
    user_id = await _save_verified_account(
        access_level_application, test_database_engine
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, NEW_ADDRESS_BODY
    )

    # Assert: the profile is complete, but the account can only read.
    assert response.status_code == 200
    assert response.json().get("account_status") == "active"
    assert response.json().get("is_read_only") is True
    assert await _read_trials(test_database_engine, user_id) == []


async def test_completion_of_a_returning_person_starts_no_trial(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange
    earlier_user = build_user()
    earlier_user_id = earlier_user.id
    await save_and_commit_rows(
        test_database_engine, build_plan(PlanType.TRIAL), earlier_user
    )
    user_id = await _save_verified_account(
        access_level_application, test_database_engine, previous_user_id=earlier_user_id
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, NEW_ADDRESS_BODY
    )

    # Assert
    assert response.status_code == 200
    assert response.json().get("account_status") == "active"
    assert await _read_trials(test_database_engine, user_id) == []


async def test_reactivated_account_gets_no_new_trial(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange: the profile was completed before, so this is not the first time.
    await save_and_commit_rows(test_database_engine, build_plan(PlanType.TRIAL))
    user_id = await _save_verified_account(
        access_level_application,
        test_database_engine,
        profile_completed_at=datetime(2026, 2, 1, tzinfo=UTC),
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, NEW_ADDRESS_BODY
    )

    # Assert
    assert response.status_code == 200
    assert await _read_trials(test_database_engine, user_id) == []


async def test_failed_trial_start_leaves_the_profile_incomplete(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange: the trial is saved, then something fails.
    create_trial = billing_repository.create_trial_if_missing

    async def create_trial_and_fail(*arguments: object, **values: object) -> bool:
        await create_trial(*arguments, **values)  # type: ignore[arg-type]
        raise RuntimeError("invented failure")

    monkeypatch.setattr(
        billing_repository, "create_trial_if_missing", create_trial_and_fail
    )
    await save_and_commit_rows(test_database_engine, build_plan(PlanType.TRIAL))
    user_id = await _save_verified_account(
        access_level_application, test_database_engine
    )

    # Act
    response = await request_own_account_change(
        server_error_client, signing_key, user_id, NEW_ADDRESS_BODY
    )

    # Assert: both are saved together, or nothing.
    assert response.status_code == 500
    assert await _read_account_status(test_database_engine, user_id) == "verified"
    assert await _read_trials(test_database_engine, user_id) == []


async def test_two_completions_at_once_give_one_trial_and_two_answers(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange: the request that saves the trial waits before its commit until
    # the other request waits in the database. So both really overlap.
    create_trial = billing_repository.create_trial_if_missing

    async def create_trial_and_wait(*arguments: object, **values: object) -> bool:
        is_new = await create_trial(*arguments, **values)  # type: ignore[arg-type]
        await wait_until_a_statement_waits(test_database_engine)
        return is_new

    monkeypatch.setattr(
        billing_repository, "create_trial_if_missing", create_trial_and_wait
    )
    await save_and_commit_rows(test_database_engine, build_plan(PlanType.TRIAL))
    # A fresh login time, so no request changes it.
    user_id = await _save_verified_account(
        access_level_application, test_database_engine, last_login_at=NOW
    )

    # Act
    responses = await asyncio.gather(
        *(
            request_own_account_change(
                access_level_client, signing_key, user_id, NEW_ADDRESS_BODY
            )
            for _ in range(2)
        )
    )

    # Assert
    assert [response.status_code for response in responses] == [200, 200]
    assert [response.json().get("account_status") for response in responses] == [
        "active",
        "active",
    ]
    assert len(await _read_trials(test_database_engine, user_id)) == 1
