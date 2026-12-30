"""API tests: `/api/v1/me/push-subscriptions` (API_DESIGN §4.3, MEMORY D-377).

The users have no plan, so every test runs with a read-only account. All
browsers and their keys are invented, and nothing is ever sent.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.notifications.models import PushSubscription
from app.features.users.constants import AccountStatus
from app.integrations.web_push.base import PushSubscriptionTarget
from tests.support.authenticated_requests import NOW
from tests.support.own_account_requests import (
    build_fresh_login_header,
    save_encrypted_user_for_application,
)
from tests.support.problem_details import read_field_errors, read_problem_code
from tests.support.push_subscription_rows import (
    build_browser_target,
    build_push_subscription,
    build_subscription_body,
)

pytestmark = [allure.feature("notifications"), allure.story("MEMORY D-377")]

ROUTE_PATH = "/api/v1/me/push-subscriptions"
WRONG_ADDRESS = [("/endpoint_url", "invalid_format")]


@dataclass(frozen=True)
class Person:
    """One logged-in user of a test."""

    user_id: UUID
    client: httpx.AsyncClient
    headers: dict[str, str]

    async def save(
        self, target: PushSubscriptionTarget, **values: object
    ) -> httpx.Response:
        """Send the browser of this user."""
        return await self.client.post(
            ROUTE_PATH,
            json=build_subscription_body(target, **values),
            headers=self.headers,
        )

    async def list_items(self) -> list[dict[str, object]]:
        """Read the browsers of this user."""
        response = await self.client.get(ROUTE_PATH, headers=self.headers)
        assert response.status_code == 200
        items = response.json().get("items")
        assert isinstance(items, list)
        return items

    async def delete(self, push_subscription_id: object) -> httpx.Response:
        """Delete one browser."""
        return await self.client.delete(
            f"{ROUTE_PATH}/{push_subscription_id}", headers=self.headers
        )


@pytest.fixture
async def people(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> tuple[Person, Person]:
    """Save two users on a server that can send push messages."""
    access_level_application.state.is_web_push_available = True
    first, second = [
        Person(
            user_id := await save_encrypted_user_for_application(
                access_level_application,
                test_database_engine,
                AccountStatus.ACTIVE,
                name,
            ),
            server_error_client,
            build_fresh_login_header(signing_key, user_id),
        )
        for name in ("first", "second")
    ]
    return first, second


async def _read_rows(engine: AsyncEngine) -> Sequence[PushSubscription]:
    async with create_session_factory(engine)() as session:
        result = await session.scalars(
            select(PushSubscription).order_by(PushSubscription.endpoint_url)
        )
        return result.all()


async def _save_rows(engine: AsyncEngine, rows: list[PushSubscription]) -> None:
    async with create_session_factory(engine)() as session:
        session.add_all(rows)
        await session.commit()


def _build_old_rows(user_id: UUID, names: Sequence[str]) -> list[PushSubscription]:
    # The first name was saved or used longest ago.
    return [
        build_push_subscription(
            user_id,
            build_browser_target(name),
            updated_at=NOW - timedelta(days=100 - position),
        )
        for position, name in enumerate(names)
    ]


def _read_names(rows: Sequence[PushSubscription]) -> list[str]:
    return [row.endpoint_url.rpartition("/")[2] for row in rows]


async def test_a_new_browser_is_saved_and_never_shown(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    person, other_person = people
    target = build_browser_target("phone")

    response = await person.save(target)

    [row] = await _read_rows(test_database_engine)
    assert response.status_code == 201
    assert set(response.json()) == {"id", "device_description", "created_at"}
    assert response.json().get("id") == str(row.id)
    assert response.json().get("device_description") == "Firefox on Android"
    has_saved_values = (
        row.user_id,
        row.endpoint_url,
        row.public_key,
        row.authentication_secret,
    ) == (
        person.user_id,
        target.endpoint_url,
        target.public_key,
        target.authentication_secret,
    )
    assert has_saved_values
    assert await person.list_items() == [response.json()]
    assert await other_person.list_items() == []


async def test_the_list_shows_the_newest_browser_first(
    people: tuple[Person, Person],
) -> None:
    person, _ = people
    for name in ("one", "two", "three"):
        await person.save(build_browser_target(name), device_description=name)

    items = await person.list_items()

    assert [item.get("device_description") for item in items] == ["three", "two", "one"]


async def test_the_same_browser_again_changes_its_row(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    person, _ = people
    first_response = await person.save(build_browser_target("phone"))
    new_target = build_browser_target("phone")

    response = await person.save(new_target, device_description=None)

    [row] = await _read_rows(test_database_engine)
    assert response.status_code == 200
    assert response.json() == first_response.json() | {"device_description": None}
    has_new_keys = (row.public_key, row.authentication_secret) == (
        new_target.public_key,
        new_target.authentication_secret,
    )
    assert has_new_keys


async def test_the_same_values_again_count_as_a_use(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    person, _ = people
    target = build_browser_target("phone")
    old_time = NOW - timedelta(days=100)
    await _save_rows(
        test_database_engine,
        [build_push_subscription(person.user_id, target, updated_at=old_time)],
    )

    response = await person.save(target)

    [row] = await _read_rows(test_database_engine)
    assert response.status_code == 200
    assert row.updated_at > old_time


async def test_a_user_deletes_only_an_own_browser(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    person, other_person = people
    for name in ("laptop", "phone"):
        await person.save(build_browser_target(name))
    [phone, _] = await person.list_items()

    foreign_response = await other_person.delete(phone.get("id"))
    unknown_response = await person.delete(uuid4())
    names_before = _read_names(await _read_rows(test_database_engine))
    response = await person.delete(phone.get("id"))
    second_response = await person.delete(phone.get("id"))

    assert names_before == ["laptop", "phone"]
    assert response.status_code == 204
    assert _read_names(await _read_rows(test_database_engine)) == ["laptop"]
    for refused in (foreign_response, unknown_response, second_response):
        assert refused.status_code == 404
        assert read_problem_code(refused) == "not_found"


async def test_a_shared_device_moves_to_the_next_user(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    person, next_person = people
    target = build_browser_target("shared")
    await person.save(build_browser_target("own"))
    old_response = await person.save(target, device_description="Text of the first")

    response = await next_person.save(target, device_description=None)

    assert response.status_code == 201
    assert response.json().get("id") != old_response.json().get("id")
    # Nothing of the user before is shown.
    assert response.json().get("device_description") is None
    assert [item.get("id") for item in await next_person.list_items()] == [
        response.json().get("id")
    ]
    assert len(await person.list_items()) == 1
    rows = await _read_rows(test_database_engine)
    assert [row.user_id for row in rows] == [person.user_id, next_person.user_id]


@pytest.mark.parametrize("other_key", ["public_key", "authentication_secret"])
async def test_a_known_address_with_another_key_looks_like_a_wrong_one(
    people: tuple[Person, Person],
    test_database_engine: AsyncEngine,
    caplog: pytest.LogCaptureFixture,
    other_key: str,
) -> None:
    person, attacker = people
    target = build_browser_target("shared")
    await person.save(target)
    new_value = getattr(build_browser_target("shared"), other_key)

    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await attacker.save(replace(target, **{other_key: new_value}))
    wrong_response = await attacker.save(target, endpoint_url="https://example.com/x")

    assert response.status_code == 422
    assert read_problem_code(response) == "validation_failed"
    assert read_field_errors(response) == WRONG_ADDRESS
    # Word for word the same answer, apart from the id of the request.
    answers = [
        {name: value for name, value in answer.json().items() if name != "request_id"}
        for answer in (response, wrong_response)
    ]
    assert answers[0] == answers[1]
    [row] = await _read_rows(test_database_engine)
    is_unchanged = (row.user_id, row.public_key, row.authentication_secret) == (
        person.user_id,
        target.public_key,
        target.authentication_secret,
    )
    assert is_unchanged
    logged_text = " ".join(
        str(value) for record in caplog.records for value in vars(record).values()
    )
    is_hidden = target.endpoint_url not in logged_text
    assert is_hidden


@pytest.mark.parametrize(
    ("values", "field_errors"),
    [
        ({"endpoint_url": "https://example.com/x"}, WRONG_ADDRESS),
        ({"endpoint_url": "http://fcm.googleapis.com/x"}, WRONG_ADDRESS),
        ({"endpoint_url": "https://127.0.0.1/x"}, WRONG_ADDRESS),
        (
            {"endpoint_url": "https://fcm.googleapis.com.example.org/x"},
            WRONG_ADDRESS,
        ),
        ({"endpoint_url": "https://xn--a.push.apple.com/x"}, WRONG_ADDRESS),
        (
            {"endpoint_url": "https://xn--99999999.notify.windows.com/x"},
            WRONG_ADDRESS,
        ),
        ({"endpoint_url": ""}, WRONG_ADDRESS),
        ({"endpoint_url": None}, WRONG_ADDRESS),
        ({"public_key": ""}, [("/public_key", "invalid_format")]),
        ({"public_key": "A" * 87}, [("/public_key", "invalid_format")]),
        (
            {"authentication_secret": "A" * 21},
            [("/authentication_secret", "invalid_format")],
        ),
        (
            {"authentication_secret": "A" * 21 + "="},
            [("/authentication_secret", "invalid_format")],
        ),
        ({"device_description": "a" * 201}, [("/device_description", "too_long")]),
        (
            {"device_description": "Firefox\non Android"},
            [("/device_description", "invalid_format")],
        ),
        (
            {"device_description": "Firefox\x00"},
            [("/device_description", "invalid_format")],
        ),
        (
            {"device_description": "\u202eFirefox"},
            [("/device_description", "invalid_format")],
        ),
        ({"user_id": "x"}, [("/user_id", "invalid_format")]),
    ],
)
async def test_a_wrong_value_is_refused(
    people: tuple[Person, Person],
    test_database_engine: AsyncEngine,
    values: dict[str, object],
    field_errors: list[tuple[str, str]],
) -> None:
    person, _ = people

    response = await person.save(build_browser_target("phone"), **values)

    assert response.status_code == 422
    assert read_field_errors(response) == field_errors
    assert await _read_rows(test_database_engine) == []


@pytest.mark.parametrize(
    ("sent_text", "saved_text"),
    [
        ("", None),
        ("   ", None),
        ("  Firefox  ", "Firefox"),
        ("a" * 200, "a" * 200),
        ("আমার ফোন 📱", "আমার ফোন 📱"),
    ],
)
async def test_the_description_is_cleaned(
    people: tuple[Person, Person], sent_text: str, saved_text: str | None
) -> None:
    person, _ = people

    response = await person.save(
        build_browser_target("phone"), device_description=sent_text
    )

    assert response.status_code == 201
    assert response.json().get("device_description") == saved_text


async def test_an_eleventh_browser_replaces_the_one_unused_for_longest(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    person, other_person = people
    names = [f"b{number:02d}" for number in range(10)]
    # Saved in another order than used, so the order of saving does not count.
    rows = _build_old_rows(person.user_id, [*names[5:], *names[:5]])
    other_rows = _build_old_rows(other_person.user_id, ["other-old"])
    await _save_rows(test_database_engine, [*rows, *other_rows])

    response = await person.save(build_browser_target("b99"))

    names_after = _read_names(await _read_rows(test_database_engine))
    assert response.status_code == 201
    assert names_after == [*names[:5], *names[6:], "b99", "other-old"]


async def test_a_known_browser_at_the_limit_replaces_nothing(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    person, _ = people
    names = [f"b{number:02d}" for number in range(10)]
    await _save_rows(test_database_engine, _build_old_rows(person.user_id, names))

    response = await person.save(build_browser_target("b00"))

    assert response.status_code == 200
    assert _read_names(await _read_rows(test_database_engine)) == names


async def test_a_moved_browser_counts_for_the_limit_of_the_new_user(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    person, next_person = people
    names = [f"b{number:02d}" for number in range(10)]
    await _save_rows(test_database_engine, _build_old_rows(next_person.user_id, names))
    target = build_browser_target("shared")
    await person.save(target)

    response = await next_person.save(target)

    rows = await _read_rows(test_database_engine)
    assert response.status_code == 201
    assert _read_names(rows) == [*names[1:], "shared"]
    assert {row.user_id for row in rows} == {next_person.user_id}


async def test_one_browser_many_times_at_once_gives_one_row(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    person, _ = people
    target = build_browser_target("phone")

    responses = await asyncio.gather(*(person.save(target) for _ in range(5)))

    assert sorted(answer.status_code for answer in responses) == [200] * 4 + [201]
    assert len({answer.json().get("id") for answer in responses}) == 1
    assert len(await _read_rows(test_database_engine)) == 1


async def test_two_users_with_one_browser_at_once_leave_one_row(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    target = build_browser_target("shared")

    responses = await asyncio.gather(*(person.save(target) for person in people * 2))

    assert {answer.status_code for answer in responses} <= {200, 201}
    [row] = await _read_rows(test_database_engine)
    # Only the user who came last sees the browser.
    for person in people:
        assert len(await person.list_items()) == int(person.user_id == row.user_id)


async def test_two_users_with_other_keys_at_once_give_no_server_error(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    responses = await asyncio.gather(
        *(person.save(build_browser_target("shared")) for person in people)
    )

    assert sorted(answer.status_code for answer in responses) == [201, 422]
    assert len(await _read_rows(test_database_engine)) == 1


async def test_two_users_who_swap_their_browsers_never_block_each_other(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    first, second = people
    targets = [build_browser_target("one"), build_browser_target("two")]
    await first.save(targets[0])
    await second.save(targets[1])

    # Each round both users take the browser of the other one.
    for _ in range(5):
        targets.reverse()
        responses = await asyncio.gather(
            first.save(targets[0]), second.save(targets[1])
        )
        assert [answer.status_code for answer in responses] == [201, 201]

    rows = await _read_rows(test_database_engine)
    assert _read_names(rows) == ["one", "two"]
    assert {row.user_id for row in rows} == {first.user_id, second.user_id}


async def test_the_limit_holds_for_new_browsers_at_once(
    people: tuple[Person, Person], test_database_engine: AsyncEngine
) -> None:
    person, _ = people
    old_names = [f"b{number:02d}" for number in range(9)]
    await _save_rows(test_database_engine, _build_old_rows(person.user_id, old_names))
    new_names = [f"c{number}" for number in range(4)]

    responses = await asyncio.gather(
        *(person.save(build_browser_target(name)) for name in new_names)
    )

    assert [answer.status_code for answer in responses] == [201] * 4
    names_after = _read_names(await _read_rows(test_database_engine))
    assert names_after == [*old_names[3:], *new_names]


async def test_without_the_keys_of_the_server_only_saving_is_off(
    people: tuple[Person, Person],
    access_level_application: FastAPI,
    test_database_engine: AsyncEngine,
) -> None:
    person, _ = people
    await person.save(build_browser_target("phone"))
    access_level_application.state.is_web_push_available = False

    response = await person.save(build_browser_target("laptop"))
    wrong_response = await person.save(build_browser_target("phone"), public_key="x")

    for refused in (response, wrong_response):
        assert refused.status_code == 503
        assert read_problem_code(refused) == "service_unavailable"
    assert _read_names(await _read_rows(test_database_engine)) == ["phone"]
    [item] = await person.list_items()
    assert (await person.delete(item.get("id"))).status_code == 204


@pytest.mark.parametrize("is_available", [True, False])
async def test_every_route_needs_a_login(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    *,
    is_available: bool,
) -> None:
    access_level_application.state.is_web_push_available = is_available
    body = build_subscription_body(build_browser_target("phone"))

    responses = [
        await server_error_client.get(ROUTE_PATH),
        await server_error_client.post(ROUTE_PATH, json=body),
        await server_error_client.delete(f"{ROUTE_PATH}/{uuid4()}"),
    ]

    assert [answer.status_code for answer in responses] == [401, 401, 401]
