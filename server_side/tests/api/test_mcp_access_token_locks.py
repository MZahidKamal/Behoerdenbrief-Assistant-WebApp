"""API tests: one MCP access token in two sessions at the same moment (T-286).

The first session has done its change, but not saved it yet, when the second
one starts. So the second one waits and then sees the change.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import allure
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_session_factory
from app.features.admin import repository as admin_repository
from app.features.mcp_access import service
from app.features.mcp_access.exceptions import McpAccessTokenAlreadyRevokedError
from app.features.mcp_access.models import McpAccessToken
from app.features.users.constants import AccountStatus, UserRole
from tests.factories.mcp_access_tokens import build_mcp_access_token
from tests.support.admin_requests import read_audit_rows
from tests.support.authenticated_requests import NOW, save_user
from tests.support.database_rows import save_and_commit_rows
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("mcp_access")]

SECOND = timedelta(seconds=1)


async def _save_token(engine: AsyncEngine) -> tuple[UUID, UUID]:
    admin_id = await save_user(engine, AccountStatus.ACTIVE, role=UserRole.ADMIN)
    token_id = uuid4()
    await save_and_commit_rows(engine, build_mcp_access_token(admin_id, id=token_id))
    return admin_id, token_id


async def _read_token(engine: AsyncEngine, token_id: UUID) -> McpAccessToken:
    async with create_session_factory(engine)() as session:
        return await session.get_one(McpAccessToken, token_id)


async def _run_two_sessions(
    engine: AsyncEngine, change: Callable[[AsyncSession, datetime], Awaitable[object]]
) -> tuple[bool, BaseException | None]:
    """Run the change twice and tell whether the second one waited, and its error."""

    async def run_second() -> None:
        async with create_session_factory(engine).begin() as session:
            await change(session, NOW + SECOND)

    async with create_session_factory(engine)() as session:
        await change(session, NOW)
        second = asyncio.create_task(run_second())
        await asyncio.wait({second}, timeout=0.5)
        is_second_waiting = not second.done()
        await session.commit()
    [error] = await asyncio.gather(second, return_exceptions=True)
    return is_second_waiting, error


async def test_two_uses_at_the_same_moment_write_the_time_once(
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.11")
    _, token_id = await _save_token(test_database_engine)

    async def use_token(session: AsyncSession, now: datetime) -> None:
        await service.record_access_token_use(session, token_id, clock=ManualClock(now))

    outcome = await _run_two_sessions(test_database_engine, use_token)

    assert outcome == (True, None)
    assert (await _read_token(test_database_engine, token_id)).last_used_at == NOW


async def test_two_revokes_at_the_same_moment_give_one_change(
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story("API_DESIGN §5.9")
    admin_id, token_id = await _save_token(test_database_engine)

    async def revoke_token(session: AsyncSession, now: datetime) -> None:
        await service.revoke_access_token(
            session,
            admin_audit_repository=admin_repository,
            admin_user_id=admin_id,
            token_id=token_id,
            clock=ManualClock(now),
        )

    is_second_waiting, error = await _run_two_sessions(
        test_database_engine, revoke_token
    )

    assert isinstance(error, McpAccessTokenAlreadyRevokedError)
    assert is_second_waiting
    assert (await _read_token(test_database_engine, token_id)).revoked_at == NOW
    assert len(await read_audit_rows(test_database_engine, admin_id)) == 1
