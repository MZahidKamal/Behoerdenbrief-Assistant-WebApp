"""API tests: only an admin with the second factor reaches the knowledge routes."""

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.knowledge.admin_router import router
from app.features.users.constants import UserRole
from tests.support.admin_requests import (
    read_audit_rows,
    save_account_and_build_header,
)
from tests.support.authenticated_requests import assert_problem
from tests.support.knowledge_requests import read_source, save_source

pytestmark = [allure.feature("knowledge")]

ACCESS_STORY = "API_DESIGN §2.2"
ADMIN_PATH_PREFIX = "/api/v1/admin"

# Every admin route of the feature: method, path and body. The POST body is not
# complete: the access is checked first, so the body never matters here.
SOURCES_PATH = "/knowledge-sources"
SOURCE_PATH = "/knowledge-sources/{knowledge_source_id}"
SETTINGS_PATH = "/settings"
ADMIN_ROUTES: list[tuple[str, str, dict[str, object] | None]] = [
    ("GET", SOURCES_PATH, None),
    ("GET", SOURCE_PATH, None),
    ("POST", SOURCES_PATH, {"source_type": "text"}),
    ("PATCH", SOURCE_PATH, {"title": "Neu"}),
    ("DELETE", SOURCE_PATH, None),
    # With a real file, both are tested in `test_admin_knowledge_pdf_uploads.py`.
    ("POST", f"{SOURCES_PATH}/pdf-uploads", None),
    ("POST", f"{SOURCE_PATH}/pdf-file", None),
    ("POST", f"{SOURCE_PATH}/reindex", None),
    ("GET", SETTINGS_PATH, None),
    ("PATCH", SETTINGS_PATH, {"recrawl_interval_days": 7}),
]


def test_access_tests_know_every_admin_route_of_the_feature() -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Act: the documentation of the routes names each method and path.
    route_names = {
        (method, getattr(route, "path", ""))
        for route in router.routes
        for method in getattr(route, "methods", set())
    }

    # Assert
    assert route_names == {(method, path) for method, path, _ in ADMIN_ROUTES}


@pytest.mark.parametrize(("method", "path", "request_body"), ADMIN_ROUTES)
@pytest.mark.parametrize(
    ("role", "mfa_level", "code", "title"),
    [
        (UserRole.USER, "aal2", "forbidden", "Forbidden"),
        (
            UserRole.ADMIN,
            "aal1",
            "mfa_required",
            "Two-factor authentication required",
        ),
    ],
    ids=["normal-user", "admin-without-second-factor"],
)
async def test_admin_knowledge_route_returns_403_when_no_full_admin(
    role: UserRole,
    mfa_level: str,
    code: str,
    title: str,
    method: str,
    path: str,
    request_body: dict[str, object] | None,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange
    user_id, header = await save_account_and_build_header(
        test_database_engine, signing_key, role, mfa_level
    )
    source_id = await save_source(test_database_engine, title="Bleibt")

    # Act
    response = await server_error_client.request(
        method,
        ADMIN_PATH_PREFIX + path.format(knowledge_source_id=source_id),
        json=request_body,
        headers=header,
    )

    # Assert: the source stays as it was, and nothing is logged.
    assert_problem(response, 403, code, title)
    source = await read_source(test_database_engine, source_id)
    assert source is not None
    assert source.title == "Bleibt"
    assert await read_audit_rows(test_database_engine, user_id) == []


@pytest.mark.parametrize(("method", "path", "request_body"), ADMIN_ROUTES)
async def test_admin_knowledge_route_returns_401_when_not_logged_in(
    method: str,
    path: str,
    request_body: dict[str, object] | None,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange
    source_id = await save_source(test_database_engine, title="Bleibt")

    # Act
    response = await server_error_client.request(
        method,
        ADMIN_PATH_PREFIX + path.format(knowledge_source_id=source_id),
        json=request_body,
    )

    # Assert
    assert_problem(response, 401, "authentication_required", "Authentication required")
    source = await read_source(test_database_engine, source_id)
    assert source is not None
    assert source.title == "Bleibt"
