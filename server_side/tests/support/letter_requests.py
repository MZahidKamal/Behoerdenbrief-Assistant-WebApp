"""Helpers for the API tests of the letter routes (MEMORY D-178)."""

from collections.abc import (
    AsyncIterable,
    AsyncIterator,
    Awaitable,
    Callable,
    Sequence,
)
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import UUID, uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.billing.constants import LimitScope, SubscriptionStatus
from app.features.letters.constants import LetterKind, LetterProcessingStatus
from app.features.letters.models import Letter, LetterPage
from app.features.transactions.models import Transaction
from app.features.transactions.service import get_monthly_usage
from app.features.users.constants import AccountStatus
from app.main import create_app
from tests.factories.authorities import build_authority
from tests.factories.letters import build_letter, build_letter_page
from tests.factories.transactions import build_transaction
from tests.support.access_tokens import sign_access_token
from tests.support.authenticated_requests import (
    NOW,
    build_bearer_header,
    build_claims,
    save_user,
)
from tests.support.database_rows import (
    add_and_flush,
    save_and_commit_rows,
    save_subscription_of_user,
)
from tests.support.form_requests import FORM_CONTENT_TYPE

LETTERS_ROUTE_PATH = "/api/v1/letters"


async def save_letter_user(
    engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    *,
    transaction_limit: int = 7,
    limit_scope: str = LimitScope.TOTAL,
    is_read_only: bool = False,
) -> tuple[UUID, dict[str, str]]:
    """Save an active user with a plan and log this user in.

    Args:
        engine: The engine for the TestDB.
        signing_key: The test signing key.
        transaction_limit: The letters per month of the plan.
        limit_scope: Whether the limit counts in total or per authority.
        is_read_only: Whether the trial of the user has ended.

    Returns:
        The user id and the login header.
    """
    # No activity yet, so every first request also writes the user row.
    user_id = await save_user(engine, AccountStatus.ACTIVE)
    days_until_end = -1 if is_read_only else 10
    await save_subscription_of_user(
        engine,
        user_id,
        SubscriptionStatus.TRIALING,
        {"transaction_limit": transaction_limit, "limit_scope": limit_scope},
        current_period_start=NOW - timedelta(days=4),
        current_period_end=NOW + timedelta(days=days_until_end),
    )
    access_token = sign_access_token(build_claims(user_id), signing_key)
    return user_id, build_bearer_header(access_token)


async def save_letter(
    engine: AsyncEngine,
    user_id: UUID,
    processing_status: str = LetterProcessingStatus.QUEUED,
    **column_values: object,
) -> tuple[UUID, str]:
    """Save an uploaded letter of this user, with its transaction and a page.

    Args:
        engine: The engine for the TestDB.
        user_id: The owner.
        processing_status: The state of the background work.
        **column_values: Columns of the letter to set.

    Returns:
        The letter id and the transaction number.
    """
    async with create_session_factory(engine).begin() as session:
        letter = build_letter(
            user_id, LetterKind.UPLOADED, processing_status, **column_values
        )
        await add_and_flush(session, letter)
        transaction = build_transaction(user_id, letter_id=letter.id)
        await add_and_flush(session, transaction)
        await add_and_flush(session, build_letter_page(letter.id))
        return letter.id, transaction.transaction_number


async def save_ready_letter(
    engine: AsyncEngine, user_id: UUID, **column_values: object
) -> UUID:
    """Save a finished letter of a new authority, with its transaction.

    Args:
        engine: The engine for the TestDB.
        user_id: The owner.
        **column_values: Columns of the letter to set.

    Returns:
        The letter id.
    """
    authority = build_authority()
    await save_and_commit_rows(engine, authority)
    letter_id, _ = await save_letter(
        engine,
        user_id,
        LetterProcessingStatus.READY,
        **({"authority_id": authority.id} | column_values),
    )
    return letter_id


def with_upload_key(
    header: dict[str, str], upload_key: UUID | None = None
) -> dict[str, str]:
    """Add the key of an upload to the headers of a request.

    Args:
        header: The other headers, for example the login.
        upload_key: The key to send. Without it, the upload gets a new one.

    Returns:
        New headers; the given ones do not change.
    """
    return header | {"Idempotency-Key": str(upload_key or uuid4())}


def build_other_server_process(application: FastAPI) -> FastAPI:
    """Build the app again, as a second server process would have it.

    Both apps use the same database, storage, queue and rate limits. Each one
    has its own upload places, so these cannot stop an upload of the other.

    Args:
        application: The app of the test.

    Returns:
        The second app.
    """
    other_application = create_app()
    for name in (
        "access_token_verifier",
        "background_task_sender",
        "clock",
        "database_session_factory",
        "encryption_keys",
        "rate_limit_groups",
        "rate_limiter",
        "storage_adapter",
    ):
        setattr(other_application.state, name, getattr(application.state, name))
    return other_application


async def upload_to_application(
    application: FastAPI,
    header: dict[str, str],
    upload_key: UUID,
    body: bytes | AsyncIterable[bytes],
) -> httpx.Response:
    """Send one letter upload to one app.

    Args:
        application: The app, so the server process, that gets the request.
        header: The login header.
        upload_key: The key of the upload.
        body: The whole form.

    Returns:
        The answer.
    """
    transport = httpx.ASGITransport(app=application, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post(
            LETTERS_ROUTE_PATH,
            content=body,
            headers=with_upload_key(header, upload_key)
            | {"Content-Type": FORM_CONTENT_TYPE},
        )


def build_page_files(
    *contents: bytes,
) -> list[tuple[str, tuple[str, bytes, str]]]:
    """Build the form parts of an upload, as httpx wants them.

    Args:
        *contents: The bytes of each file, in page order.

    Returns:
        One part per file, always in the field `pages`.
    """
    return [
        ("pages", (f"seite-{position}.bin", content, "application/octet-stream"))
        for position, content in enumerate(contents)
    ]


@dataclass(frozen=True)
class UploadState:
    """What is left of all uploads of one user.

    Attributes:
        letter_statuses: The status of every letter.
        transaction_statuses: The status of every transaction, sorted.
        page_count: The number of page rows.
        used_count: The letters that count for this month.
    """

    letter_statuses: list[str]
    transaction_statuses: list[str]
    page_count: int
    used_count: int


NOTHING_SAVED = UploadState([], [], 0, 0)
FAILED_AND_CLEANED_UP = UploadState([], ["failed"], 0, 0)


async def read_upload_state(engine: AsyncEngine, user_id: UUID) -> UploadState:
    """Read the rows of one user, with a new session.

    Args:
        engine: The engine for the TestDB.
        user_id: The user.

    Returns:
        The state that the TestDB really has.
    """
    async with create_session_factory(engine)() as session:
        letters = (
            await session.scalars(select(Letter).where(Letter.user_id == user_id))
        ).all()
        transactions = (
            await session.scalars(
                select(Transaction).where(Transaction.user_id == user_id)
            )
        ).all()
        letter_ids = {letter.id for letter in letters}
        pages = [
            page
            for page in await list_saved_pages(engine)
            if page.letter_id in letter_ids
        ]
        usage = await get_monthly_usage(session, user_id, NOW)
    return UploadState(
        letter_statuses=[letter.processing_status for letter in letters],
        transaction_statuses=sorted(
            transaction.transaction_status for transaction in transactions
        ),
        page_count=len(pages),
        used_count=0 if usage is None else usage.used_count,
    )


async def list_saved_pages(engine: AsyncEngine) -> Sequence[LetterPage]:
    """Read all page rows of the TestDB in page order.

    Args:
        engine: The engine for the TestDB.

    Returns:
        The rows.
    """
    async with create_session_factory(engine)() as session:
        return (
            await session.scalars(select(LetterPage).order_by(LetterPage.page_number))
        ).all()


@dataclass
class ObservedBody:
    """A request body that remembers how much of it the app has read.

    Attributes:
        pieces: The body, in the pieces that the client sends.
        before_piece: Steps of the test that run when the app asks for the
            piece with this position.
        read_count: The number of pieces that the app has asked for.
    """

    pieces: Sequence[bytes]
    before_piece: dict[int, Callable[[], Awaitable[None]]] = field(default_factory=dict)
    read_count: int = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        """Send the pieces one after the other.

        Yields:
            The next piece.
        """
        for position, piece in enumerate(self.pieces):
            self.read_count += 1
            if position in self.before_piece:
                await self.before_piece[position]()
            yield piece
