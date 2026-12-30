"""Helpers for the tests of the MCP server over HTTP (`/mcp`).

The real app runs with its lifespan and all its middleware. Only the counters,
the clock and the embedding model are fakes.
"""

import hashlib
import secrets
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
import httpx2
from fastapi import FastAPI
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import RateLimiter
from app.integrations.embeddings.base import EmbeddingProvider
from app.main import create_app
from tests.factories.mcp_access_tokens import build_mcp_access_token
from tests.support.authenticated_requests import NOW
from tests.support.database_rows import add_and_flush, add_new_user
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.knowledge_search import get_session_factory
from tests.support.manual_clock import ManualClock
from tests.support.mcp_server import NEW_PROTOCOL, create_server_parts

MCP_URL = "http://test/mcp"


@dataclass(frozen=True, kw_only=True, repr=False)
class SavedAccessToken:
    """An access token of a partner, with the text that only the partner has.

    Attributes:
        id: The id of the row.
        text: The token.
    """

    id: UUID
    text: str

    @property
    def header(self) -> dict[str, str]:
        """The header of a good request."""
        return {"Authorization": f"Bearer {self.text}"}


@dataclass(frozen=True, kw_only=True, repr=False)
class McpHttpTest:
    """The running app and its fakes.

    Attributes:
        application: The app. Its lifespan has started.
        http_client: Sends plain requests, also wrong ones.
        counter_store: The counters of the rate limiter.
        clock: The time of the token check and of the limits.
    """

    application: FastAPI
    http_client: httpx.AsyncClient
    counter_store: InMemoryRateLimitCounterStore
    clock: ManualClock

    @asynccontextmanager
    async def connect(
        self, access_token: SavedAccessToken, mode: str = NEW_PROTOCOL
    ) -> AsyncIterator[Client]:
        """Connect the client of the SDK over HTTP.

        Args:
            access_token: The token that the client sends.
            mode: The generation of the protocol.

        Yields:
            The connected client.
        """
        async with (
            httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.application),
                headers=access_token.header,
            ) as http_client,
            Client(
                streamable_http_client(MCP_URL, http_client=http_client), mode=mode
            ) as client,
        ):
            yield client

    async def post(
        self, headers: Mapping[str, str], message: object = None
    ) -> httpx.Response:
        """Send one plain request with a JSON body.

        Args:
            headers: The headers next to `Accept` and `Content-Type`.
            message: The body; `None` for a list of the tools.

        Returns:
            The answer.
        """
        return await self.http_client.post(
            "/mcp",
            json=build_message("tools/list") if message is None else message,
            headers={"Accept": "application/json", **headers},
        )

    def get_count(self, group_name: str) -> int:
        """Count the requests that one rate limit group has counted.

        Args:
            group_name: The name of the group.

        Returns:
            The sum of all its counters.
        """
        return sum(
            count
            for key, count in self.counter_store.counters.items()
            if key.startswith(f"rate_limit:{group_name}:")
        )


def build_message(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build a message of the older protocol, which needs no other header.

    Args:
        method: The method.
        params: Its parameters.

    Returns:
        The JSON-RPC request.
    """
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}


async def save_access_token(
    session: AsyncSession, **column_values: object
) -> SavedAccessToken:
    """Save and commit an access token whose text the test knows.

    Args:
        session: The session of the test.
        **column_values: Columns to set, for example `revoked_at`.

    Returns:
        The token.
    """
    text = secrets.token_urlsafe(32)
    admin_user = await add_new_user(session)
    row = build_mcp_access_token(
        admin_user.id,
        token_hash=hashlib.sha256(text.encode()).hexdigest(),
        token_prefix=text[:8],
        **column_values,
    )
    await add_and_flush(session, row)
    saved_token = SavedAccessToken(id=row.id, text=text)
    await session.commit()
    return saved_token


def create_mcp_application(
    session: AsyncSession,
    provider: EmbeddingProvider | None = None,
    *,
    clock: ManualClock,
    counter_store: InMemoryRateLimitCounterStore,
) -> FastAPI:
    """Create the real app for the TestDB, with the fakes.

    Args:
        session: A session of the test, whose database the app uses.
        provider: Gives the vectors; `None` for the plain fake.
        clock: The time of the app.
        counter_store: The counters of the rate limiter.

    Returns:
        The app. Its lifespan has not started.
    """
    application = create_app()
    application.state.clock = clock
    application.state.rate_limiter = RateLimiter(counter_store, clock)
    application.state.database_session_factory = get_session_factory(session)
    application.state.mcp_server_parts = create_server_parts(session, provider)
    return application


@asynccontextmanager
async def run_mcp_http_test(
    session: AsyncSession, provider: EmbeddingProvider | None = None
) -> AsyncIterator[McpHttpTest]:
    """Start the app, and stop it after the test.

    It is no fixture: a fixture starts and stops in two tasks, and the SDK must
    be stopped by the task that has started it.

    Args:
        session: A session of the test, whose database the app uses.
        provider: Gives the vectors; `None` for the plain fake.

    Yields:
        The running app and its fakes.
    """
    clock = ManualClock(NOW)
    counter_store = InMemoryRateLimitCounterStore()
    application = create_mcp_application(
        session, provider, clock=clock, counter_store=counter_store
    )
    test_error: Exception | None = None
    async with (
        application.router.lifespan_context(application),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application, raise_app_exceptions=False),
            base_url="http://test",
        ) as http_client,
    ):
        try:
            yield McpHttpTest(
                application=application,
                http_client=http_client,
                counter_store=counter_store,
                clock=clock,
            )
        except Exception as error:
            # The task group of the SDK would pack a failed `assert` into an
            # `ExceptionGroup`. So the app stops first.
            test_error = error
    if test_error is not None:
        raise test_error
