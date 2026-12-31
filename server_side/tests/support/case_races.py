"""Helpers for races between two changes of one user (MEMORY D-178, D-228).

Each race uses two real connections. One transaction stays open until the other
one waits for it, so the order is the same in every run.
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import create_session_factory
from app.features.letters import composed_letter_service, header_service
from app.features.letters import service as letters_service
from app.features.letters.header_schemas import LetterHeaderRequest
from tests.support.authenticated_requests import (
    NOW,
    build_bearer_header,
    sign_token_with_authentications,
)
from tests.support.blocked_work import wait_until_blocked
from tests.support.case_requests import CaseTestUser


@dataclass(frozen=True)
class CaseRace:
    """The user of a race, and the same changes without their commit."""

    user: CaseTestUser
    application: FastAPI

    @asynccontextmanager
    async def _open_transaction(self) -> AsyncIterator[AsyncSession]:
        async with create_session_factory(self.user.engine)() as session:
            yield session

    @asynccontextmanager
    async def open_confirmation(self, letter_id: UUID) -> AsyncIterator[AsyncSession]:
        """Confirm a header and keep the transaction open."""
        async with self._open_transaction() as session:
            state = self.application.state
            await header_service.confirm_header(
                session,
                user_id=self.user.user_id,
                letter_id=letter_id,
                encryption_keys=state.encryption_keys,
                case_reference_hash_key=state.case_reference_hash_key,
                clock=state.clock,
            )
            yield session

    @asynccontextmanager
    async def open_correction(
        self, letter_id: UUID, header: dict[str, Any]
    ) -> AsyncIterator[AsyncSession]:
        """Correct a header and keep the transaction open."""
        async with self._open_transaction() as session:
            state = self.application.state
            await header_service.create_header_version(
                session,
                user_id=self.user.user_id,
                letter_id=letter_id,
                header_request=LetterHeaderRequest.model_validate(header),
                encryption_keys=state.encryption_keys,
                case_reference_hash_key=state.case_reference_hash_key,
                clock=state.clock,
            )
            yield session

    @asynccontextmanager
    async def open_deletion(self, letter_id: UUID) -> AsyncIterator[AsyncSession]:
        """Delete a letter and keep the transaction open."""
        async with self._open_transaction() as session:
            state = self.application.state
            await letters_service.delete_letter(
                session,
                user_id=self.user.user_id,
                letter_id=letter_id,
                storage_adapter=state.storage_adapter,
                task_sender=state.background_task_sender,
                clock=state.clock,
            )
            yield session

    @asynccontextmanager
    async def open_composition(
        self, case_id: str, request_key: UUID
    ) -> AsyncIterator[AsyncSession]:
        """Start a letter from a case and keep the transaction open."""
        async with self._open_transaction() as session:
            state = self.application.state
            await composed_letter_service.create_composed_letter(
                session,
                user_id=self.user.user_id,
                case_id=UUID(case_id),
                request_key=request_key,
                encryption_keys=state.encryption_keys,
                clock=state.clock,
            )
            yield session

    async def finish_after(
        self, session: AsyncSession, request: Awaitable[httpx.Response]
    ) -> httpx.Response:
        """Send a request, wait until it is blocked, then commit the first change.

        Args:
            session: The open transaction of the first change.
            request: The second change.

        Returns:
            The answer of the second change.
        """
        work = asyncio.ensure_future(request)
        await wait_until_blocked(self.user.engine, work)
        await session.commit()
        return await work


async def start_case_race(user: CaseTestUser, application: FastAPI) -> CaseRace:
    """Prepare the user of a race.

    Args:
        user: The user with an authority.
        application: The app with the keys and the clock.

    Returns:
        The race.
    """
    # The first request of a day changes the row of the user. In a race it would
    # wait for that row, and a missing lock of a letter or a case would not show.
    response = await user.list_cases()
    assert response.status_code == 200
    return CaseRace(user=user, application=application)


async def delete_account(
    user: CaseTestUser, signing_key: ec.EllipticCurvePrivateKey
) -> httpx.Response:
    """Delete the account of a user over the API.

    Args:
        user: The user.
        signing_key: The test signing key.

    Returns:
        The answer.
    """
    # The deletion needs a login of the last minutes.
    access_token = sign_token_with_authentications(
        user.user_id, signing_key, [("password", NOW - timedelta(minutes=1))]
    )
    return await user.client.request(
        "DELETE",
        "/api/v1/me",
        json={"confirmation": "delete_my_account"},
        headers=build_bearer_header(access_token),
    )
