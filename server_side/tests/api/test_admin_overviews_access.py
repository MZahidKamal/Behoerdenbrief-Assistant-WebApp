"""API tests: only a full admin reaches a route of the admin panel.

The tests read the routes from the app itself. So a new admin route is tested
without a change here, and one without the access check is found.
"""

import re
from datetime import timedelta
from uuid import uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.admin.models import AdminAuditLog
from app.features.users.constants import UserRole
from tests.support.admin_lists import (
    AUDIT_LOGS_PATH,
    INVOICES_PATH,
    TRANSACTIONS_PATH,
    USERS_PATH,
)
from tests.support.admin_requests import FRESH_SESSION_START
from tests.support.authenticated_requests import (
    NOW,
    build_bearer_header,
    save_user_and_sign_admin_token,
)

pytestmark = [allure.feature("admin")]

ACCESS_STORY = "API_DESIGN §2.2"
ADMIN_PATH_PREFIX = "/api/v1/admin/"


def _list_admin_routes(application: FastAPI) -> list[tuple[str, str]]:
    return sorted(
        (method, route.path or "")
        for route in iter_route_contexts(application.routes)
        for method in (route.methods or set()) - {"HEAD"}
        if (route.path or "").startswith(ADMIN_PATH_PREFIX)
    )


async def _ask_every_admin_route(
    application: FastAPI, client: httpx.AsyncClient, header: dict[str, str]
) -> dict[tuple[str, str], tuple[int, object]]:
    # Any UUID fits every part of a path. The access check runs before the body.
    answers: dict[tuple[str, str], tuple[int, object]] = {}
    for method, path in _list_admin_routes(application):
        filled_path = re.sub(r"\{\w+\}", str(uuid4()), path)
        response = await client.request(method, filled_path, headers=header)
        answers[(method, path)] = (response.status_code, response.json().get("code"))
    return answers


async def _count_audit_entries(engine: AsyncEngine) -> int:
    async with engine.connect() as connection:
        result = await connection.execute(
            select(func.count()).select_from(AdminAuditLog)
        )
        return result.scalar_one()


def test_the_app_has_the_four_lists_of_the_admin_panel(
    access_level_application: FastAPI,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    routes = _list_admin_routes(access_level_application)

    for path in (TRANSACTIONS_PATH, USERS_PATH, INVOICES_PATH, AUDIT_LOGS_PATH):
        assert ("GET", path) in routes


@pytest.mark.parametrize(
    ("role", "mfa_level", "session_age", "code"),
    [
        (UserRole.USER, "aal2", timedelta(minutes=10), "forbidden"),
        (UserRole.ADMIN, "aal1", timedelta(minutes=10), "mfa_required"),
        (UserRole.ADMIN, "aal2", timedelta(hours=8), "admin_session_expired"),
    ],
    ids=["normal-user", "admin-without-second-factor", "admin-after-8-hours"],
)
async def test_every_admin_route_returns_403_and_logs_nothing_when_no_full_admin(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    role: UserRole,
    mfa_level: str,
    session_age: timedelta,
    code: str,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange
    _, access_token = await save_user_and_sign_admin_token(
        test_database_engine, signing_key, role, mfa_level, NOW - session_age
    )

    # Act
    answers = await _ask_every_admin_route(
        access_level_application,
        server_error_client,
        build_bearer_header(access_token),
    )

    # Assert
    routes = _list_admin_routes(access_level_application)
    assert answers == dict.fromkeys(routes, (403, code))
    assert await _count_audit_entries(test_database_engine) == 0


async def test_every_admin_route_returns_401_when_not_logged_in(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Act
    answers = await _ask_every_admin_route(
        access_level_application, server_error_client, {}
    )

    # Assert
    routes = _list_admin_routes(access_level_application)
    assert answers == dict.fromkeys(routes, (401, "authentication_required"))
    assert await _count_audit_entries(test_database_engine) == 0


@pytest.mark.parametrize(
    "path", [TRANSACTIONS_PATH, USERS_PATH, INVOICES_PATH, AUDIT_LOGS_PATH]
)
async def test_admin_list_refuses_a_normal_user_before_it_checks_the_query(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    path: str,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange
    _, access_token = await save_user_and_sign_admin_token(
        test_database_engine, signing_key, UserRole.USER, "aal2", FRESH_SESSION_START
    )

    # Act
    response = await server_error_client.get(
        path, params={"page": "x"}, headers=build_bearer_header(access_token)
    )

    # Assert: a stranger learns nothing about the query parameters.
    assert response.status_code == 403
    assert response.json().get("code") == "forbidden"
