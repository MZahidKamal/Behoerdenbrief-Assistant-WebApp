"""Helpers for the API tests of the letter header and of the cases (MEMORY D-178).

All texts are invented (SECURITY §16a).
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final
from uuid import UUID, uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import Base, create_session_factory
from app.core.encryption import decrypt_json_column_value, encrypt_json_column_value
from app.features.billing.constants import LimitScope
from app.features.cases.models import LetterCase
from app.features.letters.constants import (
    LetterHeaderVersionSource,
    LetterKind,
    LetterProcessingStatus,
)
from app.features.letters.models import Letter, LetterHeaderVersion
from tests.factories.authorities import build_authority
from tests.factories.letters import build_letter, build_letter_header_version
from tests.factories.transactions import build_transaction
from tests.support.database_rows import add_and_flush, save_and_commit_rows
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    save_letter,
    save_letter_user,
    with_upload_key,
)

CASES_ROUTE_PATH: Final = "/api/v1/cases"

INVENTED_DEADLINES: Final = [{"date": "2026-12-03", "quote": "bis zum 03.12.2026"}]
NO_SENDER: Final = {
    "department": None,
    "officer_name": None,
    "phone": None,
    "email": None,
    "address": None,
}


def build_number(
    value: str, kind: str = "aktenzeichen", label: str = "Aktenzeichen"
) -> dict[str, str]:
    """Build one reference number of a header.

    Args:
        value: The number.
        kind: The kind of the number.
        label: The label of the number.

    Returns:
        The JSON values.
    """
    return {"kind": kind, "label": label, "value": value}


def build_header(
    *numbers: dict[str, str],
    letter_date: str | None = "2026-11-12",
    officer_name: str | None = "Frau Möller",
    **header_values: object,
) -> dict[str, Any]:
    """Build a header as a client sends it, so without the deadlines.

    Args:
        *numbers: The reference numbers, from `build_number`.
        letter_date: The date of the letter.
        officer_name: The one value of the sender. `None` gives no sender.
        **header_values: Other parts to set instead of the invented ones.

    Returns:
        The JSON values.
    """
    invented_header: dict[str, object] = {
        "sender": NO_SENDER | {"officer_name": officer_name},
        "receiver": {"name": "Rahima Begum", "address": "Altweg 1\n10115 Berlin"},
        "letter_date": letter_date,
        "reference_numbers": list(numbers),
    }
    return invented_header | header_values


@dataclass(frozen=True)
class CaseTestUser:
    """A logged-in user with an authority, who works with headers and cases."""

    user_id: UUID
    login_header: dict[str, str]
    client: httpx.AsyncClient
    engine: AsyncEngine
    authority_id: UUID

    async def save_letter_with_header(
        self,
        header: dict[str, Any],
        *,
        authority_id: UUID | None = None,
        letter_kind: str = LetterKind.UPLOADED,
        confirmed_at: datetime | None = None,
    ) -> UUID:
        """Save a ready letter with header version 1.

        Args:
            header: The header. Without deadlines it gets the invented ones.
            authority_id: The authority, or `None` for the one of this user.
            letter_kind: How the letter came into the app.
            confirmed_at: When version 1 was confirmed. A composed letter needs it.

        Returns:
            The letter id.
        """
        authority_id = authority_id or self.authority_id
        if letter_kind == LetterKind.UPLOADED:
            letter_id, _ = await save_letter(
                self.engine,
                self.user_id,
                LetterProcessingStatus.READY,
                authority_id=authority_id,
            )
        else:
            letter_id = await self._save_composed_letter(authority_id)
        await self.save_header_version(
            letter_id,
            header,
            version_number=1,
            version_source=(
                LetterHeaderVersionSource.EXTRACTED
                if letter_kind == LetterKind.UPLOADED
                else LetterHeaderVersionSource.CASE
            ),
            confirmed_at=confirmed_at,
        )
        return letter_id

    async def save_header_version(
        self,
        letter_id: UUID,
        header: dict[str, Any],
        *,
        version_number: int,
        version_source: str,
        confirmed_at: datetime | None,
    ) -> None:
        """Save one header version with a really encrypted header.

        Args:
            letter_id: The letter.
            header: The header. Without deadlines it gets the invented ones.
            version_number: The number of the version.
            version_source: Who made the version.
            confirmed_at: When the version was confirmed.
        """
        version_id = uuid4()
        stored_header: dict[str, Any] = {"deadlines": INVENTED_DEADLINES, **header}
        version = build_letter_header_version(
            letter_id,
            self.user_id,
            id=version_id,
            version_number=version_number,
            version_source=version_source,
            header_encrypted=encrypt_json_column_value(
                stored_header,
                LetterHeaderVersion.__tablename__,
                "header_encrypted",
                version_id,
                TEST_ENCRYPTION_KEYS,
            ),
            confirmed_at=confirmed_at,
        )
        await save_and_commit_rows(self.engine, version)

    async def _save_composed_letter(self, authority_id: UUID) -> UUID:
        async with create_session_factory(self.engine).begin() as session:
            letter = build_letter(
                self.user_id,
                LetterKind.COMPOSED,
                LetterProcessingStatus.READY,
                authority_id=authority_id,
            )
            await add_and_flush(session, letter)
            await add_and_flush(
                session, build_transaction(self.user_id, letter_id=letter.id)
            )
            return letter.id

    async def save_confirmed_letter(
        self, header: dict[str, Any], *, authority_id: UUID | None = None
    ) -> UUID:
        """Save a ready letter and confirm its header over the API.

        Args:
            header: The header of version 1.
            authority_id: The authority, or `None` for the one of this user.

        Returns:
            The letter id.
        """
        letter_id = await self.save_letter_with_header(
            header, authority_id=authority_id
        )
        response = await self.confirm_header(letter_id)
        assert response.status_code == 200, response.text
        return letter_id

    async def get_letter(self, letter_id: UUID) -> httpx.Response:
        """Ask for one letter."""
        return await self.client.get(
            f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=self.login_header
        )

    async def get_header(self, letter_id: UUID) -> httpx.Response:
        """Ask for the header versions of a letter."""
        return await self.client.get(
            f"{LETTERS_ROUTE_PATH}/{letter_id}/header", headers=self.login_header
        )

    async def confirm_header(self, letter_id: UUID) -> httpx.Response:
        """Confirm the header of a letter."""
        return await self.client.post(
            f"{LETTERS_ROUTE_PATH}/{letter_id}/header/confirmation",
            headers=self.login_header,
        )

    async def correct_header(self, letter_id: UUID, header: object) -> httpx.Response:
        """Send a corrected header."""
        # Escaped JSON can also carry a half of a character, as a hostile client
        # can send it.
        return await self.client.post(
            f"{LETTERS_ROUTE_PATH}/{letter_id}/header/versions",
            content=json.dumps({"header": header}),
            headers=self.login_header | {"Content-Type": "application/json"},
        )

    async def delete_letter(self, letter_id: UUID) -> httpx.Response:
        """Delete a letter."""
        return await self.client.delete(
            f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=self.login_header
        )

    async def list_cases(self, authority_id: UUID | None = None) -> httpx.Response:
        """Ask for the cases of this user."""
        parameters = {} if authority_id is None else {"authority_id": str(authority_id)}
        return await self.client.get(
            CASES_ROUTE_PATH, params=parameters, headers=self.login_header
        )

    async def get_case(self, case_id: object) -> httpx.Response:
        """Ask for one case."""
        return await self.client.get(
            f"{CASES_ROUTE_PATH}/{case_id}", headers=self.login_header
        )

    async def read_case_values(self) -> dict[str, dict[str, Any]]:
        """Read every case with its history over the API.

        Returns:
            The whole case by the number that identifies it.
        """
        response = await self.list_cases()
        assert response.status_code == 200, response.text
        cases: dict[str, dict[str, Any]] = {}
        for item in response.json()["items"]:
            case_response = await self.get_case(item["id"])
            assert case_response.status_code == 200, case_response.text
            cases[item["case_reference"]["value"]] = case_response.json()
        return cases

    async def save_case(self, *numbers: dict[str, str], **header_values: Any) -> str:
        """Save an uploaded letter with a confirmed header, so it makes one case.

        Args:
            *numbers: The numbers of the header. The first one names the case.
            **header_values: Other parts of the header, for `build_header`.

        Returns:
            The id of the case.
        """
        await self.save_confirmed_letter(build_header(*numbers, **header_values))
        case_id: str = (await self.read_case_values())[numbers[0]["value"]]["id"]
        return case_id

    async def compose_letter(
        self, case_id: object, request_key: UUID | None = None
    ) -> httpx.Response:
        """Start a letter from a case.

        Args:
            case_id: The case.
            request_key: The key of the request. Without it, it is a new one.

        Returns:
            The answer.
        """
        return await self.client.post(
            f"{LETTERS_ROUTE_PATH}/composed",
            json={"case_id": str(case_id)},
            headers=with_upload_key(self.login_header, request_key),
        )

    async def link_letter(self, letter_id: UUID, case_id: UUID) -> None:
        """Link a letter to a case without the route."""
        await save_and_commit_rows(
            self.engine,
            LetterCase(letter_id=letter_id, case_id=case_id, user_id=self.user_id),
        )


async def save_case_test_user(
    engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    client: httpx.AsyncClient,
    *,
    is_read_only: bool = False,
    transaction_limit: int = 7,
    limit_scope: str = LimitScope.TOTAL,
) -> CaseTestUser:
    """Save a user with a plan and an authority, and log this user in.

    Args:
        engine: The engine for the TestDB.
        signing_key: The test signing key.
        client: The client of the test.
        is_read_only: Whether the trial of the user has ended.
        transaction_limit: The letters per month of the plan. The letters that
            the helpers save are of an earlier month.
        limit_scope: Whether the limit counts in total or per authority.

    Returns:
        The user.
    """
    user_id, login_header = await save_letter_user(
        engine,
        signing_key,
        is_read_only=is_read_only,
        transaction_limit=transaction_limit,
        limit_scope=limit_scope,
    )
    authority = build_authority()
    authority_id = uuid4()
    authority.id = authority_id
    await save_and_commit_rows(engine, authority)
    return CaseTestUser(
        user_id=user_id,
        login_header=login_header,
        client=client,
        engine=engine,
        authority_id=authority_id,
    )


async def read_stored_headers(
    engine: AsyncEngine, letter_id: UUID
) -> list[tuple[int, dict[str, Any]]]:
    """Read the header versions of a letter as the database has them.

    Args:
        engine: The engine for the TestDB.
        letter_id: The letter.

    Returns:
        The number and the decrypted header of each version, the oldest first.
    """
    async with create_session_factory(engine)() as session:
        versions = await session.scalars(
            select(LetterHeaderVersion)
            .where(LetterHeaderVersion.letter_id == letter_id)
            .order_by(LetterHeaderVersion.version_number)
        )
        stored_headers: list[tuple[int, dict[str, Any]]] = []
        for version in versions:
            header = decrypt_json_column_value(
                version.header_encrypted,
                LetterHeaderVersion.__tablename__,
                "header_encrypted",
                version.id,
                TEST_ENCRYPTION_KEYS,
            )
            assert isinstance(header, dict)
            stored_headers.append((version.version_number, header))
        return stored_headers


async def count_saved_rows(engine: AsyncEngine, models: Sequence[type[Base]]) -> int:
    """Count all rows of several tables together.

    Args:
        engine: The engine for the TestDB.
        models: The tables.

    Returns:
        The number of rows.
    """
    async with create_session_factory(engine)() as session:
        counts = [
            (
                await session.execute(select(func.count()).select_from(model))
            ).scalar_one()
            for model in models
        ]
    return sum(counts)


async def read_letter_date(engine: AsyncEngine, letter_id: UUID) -> object:
    """Read the date of a letter as the database has it.

    Args:
        engine: The engine for the TestDB.
        letter_id: The letter.

    Returns:
        The date, or `None`.
    """
    async with create_session_factory(engine)() as session:
        return await session.scalar(
            select(Letter.letter_date).where(Letter.id == letter_id)
        )
