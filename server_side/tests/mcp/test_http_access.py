"""MCP tests: who may use `/mcp`, how often, and in which order it is checked.

The real app and the TestDB, with counters in memory (SECURITY §10a.2, §11).
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import allure
import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import RateLimit
from app.features.mcp_access.models import McpAccessToken
from tests.support.authenticated_requests import NOW
from tests.support.mcp_http import (
    McpHttpTest,
    SavedAccessToken,
    run_mcp_http_test,
    save_access_token,
)

pytestmark = [allure.feature("mcp_server")]

ACCESS_STORY = "SECURITY §10a.2"
LIMIT_STORY = "SECURITY §11"
PRIVACY_STORY = "SECURITY §15"

# The allowed CORS origin of the test settings (`tests/conftest.py`).
OUR_FRONTEND = "https://app.example.test"

# Our own numbers, so a wrong value in the app fails the tests.
FAILED_CHECKS_PER_ADDRESS = 10
REGISTRATIONS = 10
REGISTRATION_PATH = "/api/v1/registrations"
REQUESTS_PER_MINUTE = 30


def _assert_problem(
    response: httpx.Response, status: int, code: str, path: str = "/mcp"
) -> None:
    # Before the body is read: another answer can have no JSON at all.
    assert response.status_code == status
    assert response.headers.get("content-type") == "application/problem+json"
    body = response.json()
    assert (body.get("code"), body.get("instance")) == (code, path)
    assert "access-control-allow-origin" not in response.headers
    assert response.headers.get("cache-control") == "no-store"
    assert response.headers.get("x-content-type-options") == "nosniff"


def _assert_nothing_is_counted(test: McpHttpTest) -> None:
    assert test.counter_store.counters == {}


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
@pytest.mark.parametrize("method", ["POST", "OPTIONS", "GET", "DELETE"])
@pytest.mark.parametrize("origin", [OUR_FRONTEND, "https://stranger.example", ""])
async def test_every_origin_is_refused_before_anything_else(
    test_database_session: AsyncSession, path: str, method: str, origin: str
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.http_client.request(
            method,
            path,
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Authorization": "Bearer wrong",
            },
        )

        _assert_problem(response, 403, "browser_origin_not_allowed", path)
        # Also a wrong token does not count: nobody has looked at it.
        _assert_nothing_is_counted(test)


async def test_origin_is_refused_with_a_valid_token_too(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ACCESS_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.post(access_token.header | {"Origin": OUR_FRONTEND})

        _assert_problem(response, 403, "browser_origin_not_allowed")
        _assert_nothing_is_counted(test)


@pytest.mark.parametrize("path", ["/mcp-other", "/api/v1/me"])
async def test_origin_rule_changes_no_other_path(
    test_database_session: AsyncSession, path: str
) -> None:
    allure.dynamic.story("SECURITY §12")

    async with run_mcp_http_test(test_database_session) as test:
        preflight = await test.http_client.options(
            path,
            headers={"Origin": OUR_FRONTEND, "Access-Control-Request-Method": "GET"},
        )

    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == OUR_FRONTEND


@pytest.mark.parametrize("method", ["GET", "DELETE", "PUT", "PATCH", "HEAD", "OPTIONS"])
async def test_only_post_is_allowed(
    test_database_session: AsyncSession, method: str
) -> None:
    allure.dynamic.story("API_DESIGN §6")

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.http_client.request(method, "/mcp")

        assert response.status_code == 405
        assert response.headers.get("allow") == "POST"
        assert test.get_count("mcp_failed_check") == 0


@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_path_with_a_slash_is_not_found_and_not_redirected(
    test_database_session: AsyncSession, method: str
) -> None:
    allure.dynamic.story("API_DESIGN §6")

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.http_client.request(method, "/mcp/")

    _assert_problem(response, 404, "not_found", "/mcp/")


async def _collect_refusals(
    test: McpHttpTest, tokens: dict[str, SavedAccessToken]
) -> dict[str, httpx.Response]:
    good = tokens["good"]
    invented = "A" * 43
    plain_headers: dict[str, dict[str, str]] = {
        "missing": {},
        "empty": {"Authorization": ""},
        "no token": {"Authorization": "Bearer "},
        "other scheme": {"Authorization": f"Basic {good.text}"},
        "no scheme": {"Authorization": good.text},
        "wrong": {"Authorization": f"Bearer {invented}"},
        "too short": {"Authorization": f"Bearer {good.text[:-1]}"},
        "revoked": tokens["revoked"].header,
        "expired": tokens["expired"].header,
    }
    responses = {name: await test.post(value) for name, value in plain_headers.items()}
    responses["two headers"] = await test.http_client.post(
        "/mcp",
        headers=[
            ("Authorization", f"Bearer {good.text}"),
            ("Authorization", f"Bearer {good.text}"),
        ],
    )
    return responses


async def test_every_bad_token_gives_the_same_answer(
    test_database_session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(ACCESS_STORY)
    tokens = {
        "good": await save_access_token(test_database_session),
        "revoked": await save_access_token(
            test_database_session, revoked_at=NOW - timedelta(days=1)
        ),
        "expired": await save_access_token(test_database_session, expires_at=NOW),
    }

    async with run_mcp_http_test(test_database_session) as test:
        with caplog.at_level(logging.DEBUG, logger="app"):
            responses = await _collect_refusals(test, tokens)

        for name, response in responses.items():
            assert (name, response.status_code) == (name, 401)
            _assert_problem(response, 401, "invalid_mcp_access_token")
            assert response.headers.get("www-authenticate") == "Bearer"
        assert len({response.text for response in responses.values()}) == 1
        assert len({repr(response.headers) for response in responses.values()}) == 1
        # Every failed check counts, also the one without a token.
        assert test.get_count("mcp_failed_check") == len(responses) == 10
        assert test.get_count("mcp_per_minute") == 0

    logged_values = repr([vars(record) for record in caplog.records])
    for token in tokens.values():
        assert token.text[:8] not in logged_values


@pytest.mark.parametrize("scheme", ["Bearer", "bearer", "BEARER"])
async def test_good_token_is_accepted_and_its_use_is_saved(
    test_database_session: AsyncSession, scheme: str
) -> None:
    allure.dynamic.story(ACCESS_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.post({"Authorization": f"{scheme} {access_token.text}"})

        assert response.status_code == 200
        assert test.get_count("mcp_failed_check") == 0

    row = await test_database_session.get_one(McpAccessToken, access_token.id)
    assert row.last_used_at == NOW


async def test_request_goes_on_when_the_last_use_cannot_be_saved(
    test_database_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(ACCESS_STORY)
    access_token = await save_access_token(test_database_session)

    async def fail(*_arguments: object, **_options: object) -> None:
        raise RuntimeError("Geheimwort")

    monkeypatch.setattr("app.mcp_server.access.record_access_token_use", fail)

    async with run_mcp_http_test(test_database_session) as test:
        with caplog.at_level(logging.DEBUG, logger="app"):
            response = await test.post(access_token.header)

    assert response.status_code == 200
    [record] = [
        record for record in caplog.records if record.name == "app.mcp_server.access"
    ]
    assert vars(record).get("mcp_access_token_id") == access_token.id
    assert vars(record).get("error_type") == "RuntimeError"
    assert "Geheimwort" not in repr(vars(record))


async def test_revoked_token_is_refused_at_the_next_request(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ACCESS_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        first_response = await test.post(access_token.header)
        row = await test_database_session.get_one(McpAccessToken, access_token.id)
        row.revoked_at = datetime.now(UTC)
        await test_database_session.commit()
        second_response = await test.post(access_token.header)

    assert first_response.status_code == 200
    _assert_problem(second_response, 401, "invalid_mcp_access_token")


async def test_too_many_failed_checks_do_not_lock_out_a_good_token(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        failed = [await test.post({}) for _ in range(FAILED_CHECKS_PER_ADDRESS)]
        one_too_many = await test.post({})
        good_response = await test.post(access_token.header)

    assert {response.status_code for response in failed} == {401}
    _assert_problem(one_too_many, 429, "rate_limited")
    assert int(one_too_many.headers.get("retry-after", "0")) > 0
    assert good_response.status_code == 200


async def _post_empty_registration(test: McpHttpTest) -> int:
    # Refused with 422 because it is empty, but it counts for the address.
    response = await test.http_client.post(REGISTRATION_PATH, json={})
    return response.status_code


async def test_failed_checks_do_not_lock_out_the_registration(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        for _ in range(FAILED_CHECKS_PER_ADDRESS):
            await test.post({})
        one_too_many = await test.post({})
        count_after_the_checks = test.get_count("authentication")
        registration_status = await _post_empty_registration(test)
        good_response = await test.post(access_token.header)

        assert one_too_many.status_code == 429
        assert count_after_the_checks == 0
        assert registration_status == 422
        assert test.get_count("authentication") == 1
        assert good_response.status_code == 200


async def test_used_up_registration_limit_does_not_change_the_token_check(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        registration_statuses = [
            await _post_empty_registration(test) for _ in range(REGISTRATIONS + 1)
        ]
        failed_response = await test.post({})
        good_response = await test.post(access_token.header)

        assert registration_statuses == [422] * REGISTRATIONS + [429]
        _assert_problem(failed_response, 401, "invalid_mcp_access_token")
        assert good_response.status_code == 200


async def test_failed_check_without_redis_gives_service_unavailable(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    async with run_mcp_http_test(test_database_session) as test:
        test.counter_store.is_unavailable = True
        response = await test.post({})

    _assert_problem(response, 503, "service_unavailable")


async def test_good_token_without_redis_gives_service_unavailable(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        test.counter_store.is_unavailable = True
        response = await test.post(access_token.header)

    _assert_problem(response, 503, "service_unavailable")


async def test_minute_limit_is_per_token_and_does_not_count_for_the_day(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    first_token = await save_access_token(test_database_session)
    second_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        # One after the other, because only four may run at the same time.
        allowed = [
            await test.post(first_token.header) for _ in range(REQUESTS_PER_MINUTE)
        ]
        refused = await test.post(first_token.header)
        other_token = await test.post(second_token.header)

        assert {response.status_code for response in allowed} == {200}
        _assert_problem(refused, 429, "rate_limited")
        assert 0 < int(refused.headers.get("retry-after", "0")) <= 60
        assert other_token.status_code == 200
        assert test.get_count("mcp_per_minute") == REQUESTS_PER_MINUTE + 2
        assert test.get_count("mcp_per_day") == REQUESTS_PER_MINUTE + 1

        test.clock.move_forward(timedelta(minutes=1))
        assert (await test.post(first_token.header)).status_code == 200


def _set_day_limit(test: McpHttpTest, limit: int) -> None:
    state = test.application.state
    state.rate_limit_groups = replace(
        state.rate_limit_groups,
        mcp_per_day=RateLimit(
            name="mcp_per_day",
            limit=limit,
            window_seconds=86_400,
            allow_requests_when_store_unavailable=False,
        ),
    )


async def test_day_limit_ends_at_midnight_utc(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        _set_day_limit(test, 2)
        statuses = [
            (await test.post(access_token.header)).status_code for _ in range(2)
        ]
        refused = await test.post(access_token.header)
        next_midnight = datetime(NOW.year, NOW.month, NOW.day, tzinfo=UTC) + timedelta(
            days=1
        )
        until_midnight = next_midnight - NOW
        test.clock.move_forward(until_midnight - timedelta(seconds=1))
        still_refused = await test.post(access_token.header)
        test.clock.move_forward(timedelta(seconds=1))
        allowed_again = await test.post(access_token.header)

    assert statuses == [200, 200]
    _assert_problem(refused, 429, "rate_limited")
    assert refused.headers.get("retry-after") == str(
        int(until_midnight.total_seconds())
    )
    assert still_refused.status_code == 429
    assert allowed_again.status_code == 200


async def test_parallel_requests_cannot_pass_the_limit(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        _set_day_limit(test, 2)
        responses = await asyncio.gather(
            *(test.post(access_token.header) for _ in range(4))
        )

    assert sorted(response.status_code for response in responses) == [
        200,
        200,
        429,
        429,
    ]


@pytest.mark.parametrize(
    ("headers", "expected_status", "expected_code"),
    [
        pytest.param(lambda _token: {}, 401, "invalid_mcp_access_token", id="token"),
        pytest.param(lambda token: token.header, 413, "request_too_large", id="body"),
    ],
)
async def test_token_is_checked_before_the_body(
    test_database_session: AsyncSession,
    headers: Callable[[SavedAccessToken], dict[str, str]],
    expected_status: int,
    expected_code: str,
) -> None:
    allure.dynamic.story(ACCESS_STORY)
    access_token = await save_access_token(test_database_session)
    too_large: dict[str, Any] = {"text": "x" * 70_000}

    async with run_mcp_http_test(test_database_session) as test:
        response = await test.post(headers(access_token), too_large)

    _assert_problem(response, expected_status, expected_code)


async def test_limits_are_checked_before_the_body(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    access_token = await save_access_token(test_database_session)

    async with run_mcp_http_test(test_database_session) as test:
        _set_day_limit(test, 1)
        await test.post(access_token.header)
        response = await test.post(access_token.header, {"text": "x" * 70_000})

    _assert_problem(response, 429, "rate_limited")
