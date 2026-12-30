"""Unit tests for the guards of the full-stack clean-up (TASKS T-358).

The clean-up deletes rows in the database that also holds the data of the
developer, so each guard is checked with values that must be refused.
"""

import json
from collections.abc import Callable
from uuid import UUID

import allure
import httpx
import pytest
from pydantic import HttpUrl, SecretStr

from app import database_models  # noqa: F401
from app.core.config import Settings, load_settings
from app.core.database import Base
from scripts.full_stack_clean_up import (
    PROTECTED_TABLE_NAMES,
    CleanUpRefusedError,
    check_target_is_local_test_stack,
    delete_emails_of_test_users,
    delete_logins_of_test_users,
    is_reserved_address,
)

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3).
CLEAN_UP_STORY = "ARCHITECTURE §9.3"

RESERVED_ADDRESS = "e2e-0123456789ab-1@full-stack-tests.example.com"
FOREIGN_ADDRESS = "someone@example.test"
LOCAL_DATABASE_URL = "postgresql://postgres:invented@127.0.0.1:54322/postgres"
RESERVED_LOGIN_ID = UUID("00000000-0000-4000-8000-000000000001")
FOREIGN_LOGIN_ID = UUID("00000000-0000-4000-8000-000000000002")


def _build_settings(**changed_values: object) -> Settings:
    local_values: dict[str, object] = {
        "app_env": "test",
        "database_url": SecretStr(LOCAL_DATABASE_URL),
        "supabase_url": HttpUrl("http://host.docker.internal:54321"),
    }
    return load_settings(environment_file=None).model_copy(
        update=local_values | changed_values
    )


def _create_client(
    answer_request: Callable[[httpx.Request], httpx.Response],
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url="http://127.0.0.1", transport=httpx.MockTransport(answer_request)
    )


def _build_email(email_id: str, *addresses: str) -> dict[str, object]:
    return {"ID": email_id, "To": [{"Address": address} for address in addresses]}


def test_guard_accepts_the_local_test_stack() -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    check_target_is_local_test_stack(_build_settings())


@pytest.mark.parametrize("app_env", ["production", "development"])
def test_guard_refuses_every_other_environment(app_env: str) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    with pytest.raises(CleanUpRefusedError, match="APP_ENV"):
        check_target_is_local_test_stack(_build_settings(app_env=app_env))


@pytest.mark.parametrize(
    "database_url",
    [
        "postgresql://postgres:invented@database.example:54322/postgres",
        "postgresql://postgres:invented@127.0.0.1:5432/postgres",
        "postgresql://postgres:invented@127.0.0.1.example:54322/postgres",
        # The part after the question mark can name another server.
        f"{LOCAL_DATABASE_URL}?host=database.example",
    ],
)
def test_guard_refuses_a_database_that_is_not_local(database_url: str) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    with pytest.raises(CleanUpRefusedError, match="database") as raised:
        check_target_is_local_test_stack(
            _build_settings(database_url=SecretStr(database_url))
        )

    assert "invented" not in str(raised.value)


@pytest.mark.parametrize(
    "supabase_url",
    ["https://project.supabase.example", "http://127.0.0.1:8000"],
)
def test_guard_refuses_a_supabase_that_is_not_local(supabase_url: str) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    with pytest.raises(CleanUpRefusedError, match="Supabase"):
        check_target_is_local_test_stack(
            _build_settings(supabase_url=HttpUrl(supabase_url))
        )


@pytest.mark.parametrize(
    "email",
    [
        "",
        FOREIGN_ADDRESS,
        # The form of the 20 users of the memory measurement.
        "test-upload-memory-0123456789ab-1@example.test",
        "e2e-0123456789ab@full-stack-tests.example.com",
        "e2e-0123456789a-1@full-stack-tests.example.com",
        "e2e-0123456789ab-1@example.com",
        "e2e-0123456789ab-1@full-stack-tests.example.com.example.org",
        "x-e2e-0123456789ab-1@full-stack-tests.example.com",
        "e2e-0123456789ab-1@full-stack-tests.example.com\n",
        "e2e-0123456789ab-1@full-stack-testsXexample.com",
    ],
)
def test_other_address_is_not_reserved(email: str) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    assert is_reserved_address(RESERVED_ADDRESS)
    assert not is_reserved_address(email)


async def test_only_logins_with_a_reserved_address_are_deleted() -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    deleted_paths: list[str] = []
    # The reserved login is on the second page, so all pages must be read.
    pages: dict[str, list[dict[str, str]]] = {
        "1": [{"id": str(FOREIGN_LOGIN_ID), "email": FOREIGN_ADDRESS}],
        "2": [{"id": str(RESERVED_LOGIN_ID), "email": RESERVED_ADDRESS}],
    }

    def answer_request(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            deleted_paths.append(request.url.path)
            return httpx.Response(200, json={})
        page = request.url.params["page"]
        return httpx.Response(200, json={"users": pages.get(page, [])})

    async with _create_client(answer_request) as client:
        deleted_count = await delete_logins_of_test_users(client)

    assert deleted_paths == [f"/auth/v1/admin/users/{RESERVED_LOGIN_ID}"]
    assert deleted_count == 1


async def test_only_emails_to_a_reserved_address_are_deleted() -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    deleted_ids: list[list[str]] = []
    found_emails = [
        _build_email("own", RESERVED_ADDRESS),
        _build_email("foreign", FOREIGN_ADDRESS),
        _build_email("shared", RESERVED_ADDRESS, FOREIGN_ADDRESS),
        _build_email("nobody"),
    ]

    def answer_request(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            deleted_ids.append(json.loads(request.content)["IDs"])
            return httpx.Response(200)
        is_first_page = request.url.params["start"] == "0"
        return httpx.Response(200, json={"messages": found_emails * is_first_page})

    async with _create_client(answer_request) as client:
        deleted_count = await delete_emails_of_test_users(client)

    assert deleted_ids == [["own"]]
    assert deleted_count == 1


async def test_no_delete_request_is_sent_when_no_email_is_found() -> None:
    allure.dynamic.story(CLEAN_UP_STORY)
    sent_methods: list[str] = []

    def answer_request(request: httpx.Request) -> httpx.Response:
        sent_methods.append(request.method)
        return httpx.Response(200, json={"messages": []})

    async with _create_client(answer_request) as client:
        deleted_count = await delete_emails_of_test_users(client)

    # Mailpit deletes ALL emails when the list of ids is empty.
    assert sent_methods == ["GET"]
    assert deleted_count == 0


def test_every_table_that_points_to_a_protected_table_is_protected() -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    # The foreign keys are off while the protected rows are deleted, so a
    # forgotten table would keep rows that point to nothing.
    pointing_tables = {
        table.name
        for table in Base.metadata.tables.values()
        for foreign_key in table.foreign_keys
        if foreign_key.column.table.name in PROTECTED_TABLE_NAMES
    }
    assert pointing_tables <= set(PROTECTED_TABLE_NAMES)
