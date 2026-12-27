"""API tests: admins create, list and revoke MCP access tokens (API_DESIGN §5.9)."""

import asyncio
import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.mcp_access import service
from app.features.mcp_access.admin_router import router
from app.features.mcp_access.exceptions import McpAccessTokenRefusedError
from app.features.mcp_access.models import McpAccessToken
from app.features.users.constants import UserRole
from tests.factories.mcp_access_tokens import build_mcp_access_token
from tests.support.admin_requests import (
    fail_every_audit_entry,
    read_audit_rows,
    save_account_and_build_header,
)
from tests.support.authenticated_requests import NOW, assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.manual_clock import ManualClock
from tests.support.problem_details import read_field_errors

pytestmark = [allure.feature("mcp_access")]

ENDPOINT_STORY = "API_DESIGN §5.9"
SECRET_STORY = "SECURITY §10a.2"  # noqa: S105  (a section of a document)
AUDIT_STORY = "PRD AD-13"

TOKENS_PATH = "/api/v1/admin/mcp-access-tokens"
MICROSECOND = timedelta(microseconds=1)
# An invented text in the form of a real token.
KNOWN_TOKEN = "Secret-Token_" + "b" * 30
KNOWN_HASH = hashlib.sha256(KNOWN_TOKEN.encode()).hexdigest()

ADMIN_ROUTES: list[tuple[str, str, dict[str, object] | None]] = [
    ("GET", "/mcp-access-tokens", None),
    ("POST", "/mcp-access-tokens", {"partner_name": "Neu"}),
    ("POST", "/mcp-access-tokens/{mcp_access_token_id}/revoke", None),
]


async def _save_token(engine: AsyncEngine, admin_id: UUID, **values: object) -> UUID:
    token_id = uuid4()
    await save_and_commit_rows(
        engine, build_mcp_access_token(admin_id, id=token_id, **values)
    )
    return token_id


async def _read_tokens(engine: AsyncEngine) -> list[McpAccessToken]:
    async with create_session_factory(engine)() as session:
        return list(await session.scalars(select(McpAccessToken)))


def test_access_tests_know_every_admin_route_of_mcp_access() -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    route_names = {
        (method, getattr(route, "path", ""))
        for route in router.routes
        for method in getattr(route, "methods", set())
    }

    assert route_names == {(method, path) for method, path, _ in ADMIN_ROUTES}


@pytest.mark.parametrize(("method", "path", "request_body"), ADMIN_ROUTES)
@pytest.mark.parametrize(
    ("role", "mfa_level", "status", "code", "title"),
    [
        (None, "", 401, "authentication_required", "Authentication required"),
        (UserRole.USER, "aal2", 403, "forbidden", "Forbidden"),
        (
            UserRole.ADMIN,
            "aal1",
            403,
            "mfa_required",
            "Two-factor authentication required",
        ),
    ],
    ids=["no-login", "normal-user", "admin-without-second-factor"],
)
async def test_mcp_access_route_is_refused_without_a_full_admin(
    role: UserRole | None,
    mfa_level: str,
    status: int,
    code: str,
    title: str,
    method: str,
    path: str,
    request_body: dict[str, object] | None,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")
    owner_id, _ = await save_account_and_build_header(test_database_engine, signing_key)
    token_id = await _save_token(test_database_engine, owner_id)
    header: dict[str, str] = {}
    if role is not None:
        _, header = await save_account_and_build_header(
            test_database_engine, signing_key, role, mfa_level
        )

    response = await server_error_client.request(
        method,
        f"/api/v1/admin{path.format(mcp_access_token_id=token_id)}",
        json=request_body,
        headers=header,
    )

    # Nothing is created and nothing is revoked.
    assert_problem(response, status, code, title)
    [stored_token] = await _read_tokens(test_database_engine)
    assert stored_token.id == token_id
    assert stored_token.revoked_at is None


async def test_create_returns_the_token_once_and_writes_the_audit_entry(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ENDPOINT_STORY)
    admin_id, header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    response = await access_level_client.post(
        TOKENS_PATH,
        json={
            "partner_name": "  Beratungsstelle ক্\u200dষ  ",
            "expires_at": "2027-06-30T02:00:00+02:00",
        },
        headers=header,
    )

    assert response.status_code == 201
    [stored_token] = await _read_tokens(test_database_engine)
    answer = response.json()
    token = answer.pop("token")
    assert stored_token.token_hash == hashlib.sha256(token.encode()).hexdigest()
    created_at = datetime.fromisoformat(answer.pop("created_at"))
    assert created_at == stored_token.created_at
    assert answer == {
        "id": str(stored_token.id),
        "partner_name": "Beratungsstelle ক্\u200dষ",
        "token_prefix": token[:8],
        "expires_at": "2027-06-30T00:00:00Z",
        "revoked_at": None,
        "last_used_at": None,
        "is_valid": True,
    }
    assert stored_token.created_by_admin_user_id == admin_id
    assert await read_audit_rows(test_database_engine, admin_id) == [
        {
            "action_type": "create",
            "target_table": "mcp_access_tokens",
            "target_id": str(stored_token.id),
            "change_details": {
                "partner_name": {"old": None, "new": "Beratungsstelle ক্\u200dষ"},
                "expires_at": {"old": None, "new": "2027-06-30T00:00:00+00:00"},
            },
        }
    ]


@pytest.mark.parametrize(
    ("request_body", "expected_end"),
    [
        ({"partner_name": "A"}, None),
        ({"partner_name": "a" * 100, "expires_at": None}, None),
        (
            {"partner_name": "A", "expires_at": "2026-12-05T12:00:00.000001Z"},
            NOW + MICROSECOND,
        ),
        (
            {"partner_name": "A", "expires_at": "2100-12-31T23:59:59Z"},
            datetime(2100, 12, 31, 23, 59, 59, tzinfo=UTC),
        ),
        (
            {"partner_name": "A", "expires_at": "2027-01-01T00:00-05:00"},
            datetime(2027, 1, 1, 5, 0, tzinfo=UTC),
        ),
    ],
    ids=["no_end", "longest_name", "earliest_end", "latest_end", "without_seconds"],
)
async def test_create_accepts_the_limits(
    request_body: dict[str, object],
    expected_end: datetime | None,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")
    _, header = await save_account_and_build_header(test_database_engine, signing_key)

    response = await access_level_client.post(
        TOKENS_PATH, json=request_body, headers=header
    )

    assert response.status_code == 201
    [stored_token] = await _read_tokens(test_database_engine)
    assert stored_token.expires_at == expected_end


@pytest.mark.parametrize(
    ("changed_values", "expected_error"),
    [
        ({"partner_name": None}, ("/partner_name", "invalid_format")),
        ({"partner_name": 5}, ("/partner_name", "invalid_format")),
        ({"partner_name": ""}, ("/partner_name", "too_short")),
        ({"partner_name": " \n"}, ("/partner_name", "too_short")),
        ({"partner_name": "a" * 101}, ("/partner_name", "too_long")),
        ({"partner_name": "A\x00B"}, ("/partner_name", "invalid_format")),
        ({"partner_name": "A\nB"}, ("/partner_name", "invalid_format")),
        ({"partner_name": "A\u2028B"}, ("/partner_name", "invalid_format")),
        ({"partner_name": "A\u200bB"}, ("/partner_name", "invalid_format")),
        ({"partner_name": "A\u202eB"}, ("/partner_name", "invalid_format")),
        ({"partner_name": "\u200d"}, ("/partner_name", "invalid_format")),
        ({"expires_at": 1_800_000_000}, ("/expires_at", "invalid_format")),
        ({"expires_at": "1800000000"}, ("/expires_at", "invalid_format")),
        ({"expires_at": "2027-06-30"}, ("/expires_at", "invalid_format")),
        ({"expires_at": "2027-06-30T00:00:00"}, ("/expires_at", "invalid_format")),
        ({"expires_at": "2027-02-30T00:00:00Z"}, ("/expires_at", "invalid_format")),
        ({"expires_at": ""}, ("/expires_at", "invalid_format")),
        ({"expires_at": True}, ("/expires_at", "invalid_format")),
        ({"expires_at": "2026-12-05T12:00:00Z"}, ("/expires_at", "out_of_range")),
        ({"expires_at": "2026-12-05T13:00:00+01:00"}, ("/expires_at", "out_of_range")),
        ({"expires_at": "2101-01-01T00:00:00Z"}, ("/expires_at", "out_of_range")),
        # In UTC this is already the next year.
        ({"expires_at": "2100-12-31T23:59:59-01:00"}, ("/expires_at", "out_of_range")),
        # In UTC these two years do not exist.
        ({"expires_at": "0001-01-01T00:00:00+14:00"}, ("/expires_at", "out_of_range")),
        ({"expires_at": "9999-12-31T23:59:59-14:00"}, ("/expires_at", "out_of_range")),
        ({"token": "x"}, ("/token", "invalid_format")),
    ],
)
async def test_create_refuses_a_wrong_value(
    changed_values: dict[str, object],
    expected_error: tuple[str, str],
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")
    admin_id, header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    response = await server_error_client.post(
        TOKENS_PATH, json={"partner_name": "A"} | changed_values, headers=header
    )

    assert response.status_code == 422
    assert read_field_errors(response) == [expected_error]
    assert await _read_tokens(test_database_engine) == []
    assert await read_audit_rows(test_database_engine, admin_id) == []


async def test_create_refuses_a_single_surrogate_in_the_name(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")
    _, header = await save_account_and_build_header(test_database_engine, signing_key)

    response = await server_error_client.post(
        TOKENS_PATH,
        content=rb'{"partner_name": "A\ud800"}',
        headers=header | {"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert await _read_tokens(test_database_engine) == []


async def test_list_shows_the_newest_first_and_the_validity(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ENDPOINT_STORY)
    admin_id, header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    cases: list[dict[str, object]] = [
        {"partner_name": "gilt"},
        {"partner_name": "endet gleich", "expires_at": NOW + MICROSECOND},
        {"partner_name": "endet jetzt", "expires_at": NOW},
        {"partner_name": "gesperrt", "revoked_at": NOW, "last_used_at": NOW},
    ]
    for days, values in enumerate(cases):
        created_at = NOW - timedelta(days=days)
        await _save_token(
            test_database_engine, admin_id, created_at=created_at, **values
        )

    response = await access_level_client.get(TOKENS_PATH, headers=header)

    assert response.status_code == 200
    items = response.json()["items"]
    assert [(item["partner_name"], item["is_valid"]) for item in items] == [
        ("gilt", True),
        ("endet gleich", True),
        ("endet jetzt", False),
        ("gesperrt", False),
    ]
    assert items[3]["revoked_at"] == items[3]["last_used_at"] == "2026-12-05T12:00:00Z"
    # The view writes no audit entry.
    assert await read_audit_rows(test_database_engine, admin_id) == []


async def test_list_pages_have_no_gap_when_the_times_are_equal(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §1.6")
    admin_id, header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    token_ids = [
        await _save_token(test_database_engine, admin_id, created_at=NOW)
        for _ in range(5)
    ]

    pages = [
        (
            await access_level_client.get(
                f"{TOKENS_PATH}?page={page}&page_size=2", headers=header
            )
        ).json()
        for page in (1, 2, 3, 4)
    ]

    assert [[item["id"] for item in page["items"]] for page in pages] == [
        [str(token_id) for token_id in sorted(token_ids)[start : start + 2]]
        for start in (0, 2, 4, 6)
    ]
    assert {page["total_items"] for page in pages} == {5}


async def test_revoke_works_also_for_an_expired_token(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ENDPOINT_STORY)
    admin_id, header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    token_id = await _save_token(test_database_engine, admin_id, expires_at=NOW)
    other_id = await _save_token(test_database_engine, admin_id)

    response = await access_level_client.post(
        f"{TOKENS_PATH}/{token_id}/revoke", headers=header
    )

    assert response.status_code == 200
    answer = response.json()
    assert (answer["id"], answer["revoked_at"], answer["is_valid"]) == (
        str(token_id),
        "2026-12-05T12:00:00Z",
        False,
    )
    revoked_times = {
        token.id: token.revoked_at for token in await _read_tokens(test_database_engine)
    }
    assert revoked_times == {token_id: NOW, other_id: None}
    assert await read_audit_rows(test_database_engine, admin_id) == [
        {
            "action_type": "update",
            "target_table": "mcp_access_tokens",
            "target_id": str(token_id),
            "change_details": {
                "revoked_at": {"old": None, "new": "2026-12-05T12:00:00+00:00"}
            },
        }
    ]


async def test_revoke_of_an_unknown_or_revoked_token_changes_nothing(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ENDPOINT_STORY)
    admin_id, header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    earlier = NOW - timedelta(days=1)
    token_id = await _save_token(test_database_engine, admin_id, revoked_at=earlier)

    unknown = await access_level_client.post(
        f"{TOKENS_PATH}/{uuid4()}/revoke", headers=header
    )
    revoked = await access_level_client.post(
        f"{TOKENS_PATH}/{token_id}/revoke", headers=header
    )

    assert (unknown.status_code, unknown.json().get("code")) == (404, "not_found")
    assert (revoked.status_code, revoked.json().get("code")) == (409, "invalid_state")
    [stored_token] = await _read_tokens(test_database_engine)
    assert stored_token.revoked_at == earlier
    assert await read_audit_rows(test_database_engine, admin_id) == []


async def test_two_revoke_requests_together_give_200_and_409(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ENDPOINT_STORY)
    # Two admins: two requests of one admin could wait at the account row.
    first_id, first_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    second_id, second_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    token_id = await _save_token(test_database_engine, first_id)

    responses = await asyncio.gather(
        *(
            access_level_client.post(f"{TOKENS_PATH}/{token_id}/revoke", headers=header)
            for header in (first_header, second_header)
        )
    )

    assert sorted(response.status_code for response in responses) == [200, 409]
    audit_rows = [
        *await read_audit_rows(test_database_engine, first_id),
        *await read_audit_rows(test_database_engine, second_id),
    ]
    assert len(audit_rows) == 1


async def test_failed_audit_entry_leaves_no_token_and_no_revoke(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(AUDIT_STORY)
    admin_id, header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    token_id = await _save_token(test_database_engine, admin_id)
    fail_every_audit_entry(monkeypatch)

    created = await server_error_client.post(
        TOKENS_PATH, json={"partner_name": "Neu"}, headers=header
    )
    revoked = await server_error_client.post(
        f"{TOKENS_PATH}/{token_id}/revoke", headers=header
    )

    assert (created.status_code, revoked.status_code) == (500, 500)
    stored_tokens = await _read_tokens(test_database_engine)
    assert [(token.id, token.revoked_at) for token in stored_tokens] == [
        (token_id, None)
    ]


def _find_secret_words(text: str) -> list[str]:
    words = {"token": KNOWN_TOKEN, "hash": KNOWN_HASH, "column": "token_hash"}
    return [name for name, word in words.items() if word in text]


async def test_token_stands_only_in_the_answer_of_its_creation(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(SECRET_STORY)
    admin_id, header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    monkeypatch.setattr(secrets, "token_urlsafe", lambda _: KNOWN_TOKEN)
    other_answers: list[httpx.Response] = []

    with caplog.at_level(logging.DEBUG, logger="app"):
        created = await server_error_client.post(
            TOKENS_PATH, json={"partner_name": "Neu"}, headers=header
        )
        revoke_path = f"{TOKENS_PATH}/{created.json()['id']}/revoke"
        # The same token again breaks the unique hash: a 500 without a value.
        other_answers.append(
            await server_error_client.post(
                TOKENS_PATH, json={"partner_name": "Neu"}, headers=header
            )
        )
        other_answers.append(await server_error_client.get(TOKENS_PATH, headers=header))
        for path in (revoke_path, revoke_path, f"{TOKENS_PATH}/{uuid4()}/revoke"):
            other_answers.append(await server_error_client.post(path, headers=header))
        async with create_session_factory(test_database_engine)() as session:
            with pytest.raises(McpAccessTokenRefusedError) as raised:
                await service.check_access_token(
                    session, KNOWN_TOKEN, clock=ManualClock(NOW)
                )

    assert created.status_code == 201
    assert created.json()["token"] == KNOWN_TOKEN
    assert KNOWN_HASH not in created.text
    assert "token_hash" not in created.text
    assert [answer.status_code for answer in other_answers] == [500, 200, 200, 409, 404]
    for answer in other_answers:
        assert _find_secret_words(f"{answer.text} {answer.headers}") == []
    # The app writes no log line at all, so also no token.
    assert caplog.records == []
    audit_rows = await read_audit_rows(test_database_engine, admin_id)
    assert [row["action_type"] for row in audit_rows] == ["create", "update"]
    # The audit entry has no prefix either.
    assert _find_secret_words(str(audit_rows)) == []
    assert KNOWN_TOKEN[:8] not in str(audit_rows)
    assert _find_secret_words(f"{raised.value} {raised.value!r}") == []
