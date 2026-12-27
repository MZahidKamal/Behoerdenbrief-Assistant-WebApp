"""Integration tests: create, check, use and revoke an access token (T-286)."""

import hashlib
import logging
import re
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PaginationParameters
from app.features.admin import repository as admin_repository
from app.features.mcp_access import repository, service
from app.features.mcp_access.constants import MCP_ACCESS_TOKEN_FORM
from app.features.mcp_access.exceptions import McpAccessTokenRefusedError
from app.features.mcp_access.models import McpAccessToken
from tests.factories.mcp_access_tokens import build_mcp_access_token
from tests.support.database_rows import add_and_flush, add_new_user
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("mcp_access")]

TOKEN_STORY = "SECURITY §10a.2"  # noqa: S105  (a section of a document)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
CLOCK = ManualClock(NOW)
MICROSECOND = timedelta(microseconds=1)
MINUTE = timedelta(minutes=1)
# An invented text in the right form.
KNOWN_TOKEN = "Known-Token_" + "a" * 31


async def _create_token(
    session: AsyncSession, expires_at: datetime | None = None
) -> service.CreatedMcpAccessToken:
    admin = await add_new_user(session)
    return await service.create_access_token(
        session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin.id,
        partner_name="Beratungsstelle",
        expires_at=expires_at,
        clock=CLOCK,
    )


async def _save_known_token(session: AsyncSession, **values: object) -> McpAccessToken:
    admin = await add_new_user(session)
    row = build_mcp_access_token(
        admin.id,
        token_hash=hashlib.sha256(KNOWN_TOKEN.encode()).hexdigest(),
        **values,
    )
    await add_and_flush(session, row)
    return row


async def _find_accepted_id(session: AsyncSession, token: str) -> UUID | None:
    # A refused token gives `None`, so a test fails on its own assert.
    try:
        return await service.check_access_token(session, token, clock=CLOCK)
    except McpAccessTokenRefusedError:
        return None


async def test_new_token_is_stored_only_as_hash_and_prefix(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TOKEN_STORY)

    created = await _create_token(test_database_session)

    row = await test_database_session.get_one(McpAccessToken, created.admin_view.id)
    assert re.fullmatch("[A-Za-z0-9_-]{43}", created.token)
    assert row.token_hash == hashlib.sha256(created.token.encode()).hexdigest()
    assert row.token_prefix == created.token[:8]
    stored_values = [
        str(getattr(row, column.key)) for column in McpAccessToken.__table__.columns
    ]
    assert created.token not in stored_values
    assert created.token not in f"{created} {created!r} {created.admin_view!r}"


async def test_new_token_is_accepted_and_gives_only_its_id(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TOKEN_STORY)
    created = await _create_token(test_database_session, NOW + MICROSECOND)

    accepted = await _find_accepted_id(test_database_session, created.token)

    assert accepted == created.admin_view.id
    assert created.admin_view.is_valid is True


async def test_end_time_is_stored_and_returned_in_utc(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §1.4")
    end_time = datetime(2027, 1, 1, 1, 0, tzinfo=timezone(timedelta(hours=2)))

    created = await _create_token(test_database_session, end_time)

    returned_time = created.admin_view.expires_at
    assert returned_time is not None
    assert returned_time.isoformat() == "2026-12-31T23:00:00+00:00"


@pytest.mark.parametrize(
    ("values", "is_accepted"),
    [
        ({}, True),
        ({"expires_at": NOW + MICROSECOND}, True),
        ({"expires_at": NOW}, False),
        ({"expires_at": NOW - MICROSECOND}, False),
        ({"revoked_at": NOW - MINUTE}, False),
        # A revoke counts at once, whatever its time is.
        ({"revoked_at": NOW + MINUTE}, False),
        ({"revoked_at": NOW, "expires_at": NOW + MINUTE}, False),
    ],
    ids=[
        "no_end",
        "ends_later",
        "ends_now",
        "ended_before",
        "revoked",
        "revoked_in_the_future",
        "revoked_before_its_end",
    ],
)
async def test_check_and_list_say_the_same_about_a_token(
    test_database_session: AsyncSession, values: dict[str, object], *, is_accepted: bool
) -> None:
    allure.dynamic.story(TOKEN_STORY)
    row = await _save_known_token(test_database_session, **values)

    accepted = await _find_accepted_id(test_database_session, KNOWN_TOKEN)
    page = await service.list_access_tokens(
        test_database_session,
        pagination=PaginationParameters(page=1, page_size=20),
        clock=CLOCK,
    )

    assert accepted == (row.id if is_accepted else None)
    assert [item.is_valid for item in page.access_tokens] == [is_accepted]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "a" * 42,
        "a" * 44,
        "a" * 1_000_000,
        "a" * 42 + "ä",
        "a" * 42 + "=",
        "a" * 42 + ".",
        f" {KNOWN_TOKEN}",
        f"{KNOWN_TOKEN} ",
        f"{KNOWN_TOKEN}\n",
        "a" * 42 + "\n",
        "a" * 42 + "\x00",
        "a" * 42 + "৪",
    ],
    ids=[
        "empty",
        "too_short",
        "too_long",
        "very_long",
        "umlaut",
        "equals_sign",
        "dot",
        "space_before",
        "space_after",
        "line_break_after",
        "line_break_inside",
        "nul",
        "bengali_digit",
    ],
)
async def test_text_that_is_no_token_starts_no_query(
    test_database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    allure.dynamic.story(TOKEN_STORY)
    await _save_known_token(test_database_session)
    query_count = 0

    async def count_query(*_arguments: object) -> None:
        nonlocal query_count
        query_count += 1

    monkeypatch.setattr(repository, "get_token_by_hash", count_query)

    assert await _find_accepted_id(test_database_session, text) is None
    assert query_count == 0


async def test_every_refused_token_gives_the_same_error_and_no_log(
    test_database_session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(TOKEN_STORY)
    revoked = await _create_token(test_database_session)
    await service.revoke_access_token(
        test_database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=(await add_new_user(test_database_session)).id,
        token_id=revoked.admin_view.id,
        clock=CLOCK,
    )
    expired = await _create_token(test_database_session, NOW)
    error_texts = set()

    with caplog.at_level(logging.DEBUG, logger="app"):
        for token in (revoked.token, expired.token, "x" * 43, "no token"):
            with pytest.raises(McpAccessTokenRefusedError) as raised:
                await service.check_access_token(
                    test_database_session, token, clock=CLOCK
                )
            error_texts.add(f"{raised.value!r}")

    assert error_texts == {
        "McpAccessTokenRefusedError('The MCP access token is not valid.')"
    }
    assert caplog.records == []


async def test_revoke_counts_for_a_session_that_has_read_the_token_before(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TOKEN_STORY)
    row = await _save_known_token(test_database_session)
    assert await _find_accepted_id(test_database_session, KNOWN_TOKEN) == row.id

    # Past the ORM, like the revoke of another session: the read row stays old.
    await test_database_session.execute(
        update(McpAccessToken)
        .where(McpAccessToken.id == row.id)
        .values(revoked_at=NOW)
        .execution_options(synchronize_session=False)
    )
    assert row.revoked_at is None

    assert await _find_accepted_id(test_database_session, KNOWN_TOKEN) is None


async def test_a_thousand_new_tokens_are_different_and_have_the_right_form(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TOKEN_STORY)
    admin = await add_new_user(test_database_session)

    tokens = {
        (
            await service.create_access_token(
                test_database_session,
                admin_audit_repository=admin_repository,
                admin_user_id=admin.id,
                partner_name="Beratungsstelle",
                expires_at=None,
                clock=CLOCK,
            )
        ).token
        for _ in range(1_000)
    }

    assert len(tokens) == 1_000
    assert all(MCP_ACCESS_TOKEN_FORM.fullmatch(token) for token in tokens)


@pytest.mark.parametrize(
    ("saved_time", "expected_time"),
    [
        (None, NOW),
        (NOW - MINUTE - MICROSECOND, NOW),
        (NOW - MINUTE, NOW - MINUTE),
        (NOW, NOW),
        (NOW + MINUTE, NOW + MINUTE),
    ],
    ids=["never_used", "older", "exactly_a_minute", "same_moment", "newer"],
)
async def test_last_use_is_written_at_most_once_a_minute(
    test_database_session: AsyncSession,
    saved_time: datetime | None,
    expected_time: datetime,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.11")
    row = await _save_known_token(test_database_session, last_used_at=saved_time)
    other = build_mcp_access_token(row.created_by_admin_user_id)
    await add_and_flush(test_database_session, other)

    await service.record_access_token_use(test_database_session, row.id, clock=CLOCK)

    await test_database_session.refresh(row)
    await test_database_session.refresh(other)
    assert row.last_used_at == expected_time
    assert other.last_used_at is None


async def test_last_use_of_a_revoked_token_is_not_written(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.11")
    row = await _save_known_token(test_database_session, revoked_at=NOW)

    await service.record_access_token_use(test_database_session, row.id, clock=CLOCK)
    await service.record_access_token_use(test_database_session, uuid4(), clock=CLOCK)

    await test_database_session.refresh(row)
    assert row.last_used_at is None


async def test_one_partner_can_have_several_tokens(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD AD-14")

    first = await _create_token(test_database_session)
    second = await _create_token(test_database_session)

    assert await _find_accepted_id(test_database_session, first.token) is not None
    assert await _find_accepted_id(test_database_session, second.token) is not None
