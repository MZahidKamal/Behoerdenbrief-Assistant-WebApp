"""API tests: a deletion and another change at the same moment (MEMORY D-228).

Each test uses two real connections. One transaction stays open until the other
one waits for it, so the order is the same in every run.
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_session_factory
from app.core.security import InvalidTokenError
from app.features.billing.constants import SubscriptionStatus
from app.features.file_deletion.service import delete_pending_files
from app.features.letters import service as letters_service
from app.features.letters.constants import LetterKind
from app.features.letters.models import Letter
from app.features.notifications.models import Reminder
from app.features.users import repository as users_repository
from app.features.users.constants import AccountStatus
from app.features.users.models import DataExport, User
from app.features.users.repository import UserAddress, UserIdentity
from app.features.users.service import keep_account_open
from tests.factories.letters import build_letter, build_letter_page
from tests.factories.replies import build_reply_document
from tests.support.authenticated_requests import (
    NOW,
    assert_problem,
    build_bearer_header,
    sign_token_with_authentications,
)
from tests.support.database_rows import save_and_commit_rows, save_subscription_of_user
from tests.support.encrypted_account_rows import (
    TEST_ENCRYPTION_KEYS,
    build_user_with_encrypted_values,
)
from tests.support.knowledge_requests import wait_until_a_statement_waits
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    build_page_files,
    save_ready_letter,
    with_upload_key,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.pending_files import make_pending_files_older, read_pending_files
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.uploaded_file_samples import JPEG_START

pytestmark = [allure.feature("users")]

RACE_STORY = "PRD H-05"
LATE_FILE_STORY = "MEMORY K-112"

ME_PATH = "/api/v1/me"
TWO_PAGES = build_page_files(JPEG_START, JPEG_START)
NEW_ADDRESS = {"address_line": "Neuweg 9", "postal_code": "80331", "city": "München"}


@dataclass(frozen=True)
class RacingUser:
    """An active user with a plan, a new login and one ready letter."""

    user_id: UUID
    letter_id: UUID
    header: dict[str, str]
    client: httpx.AsyncClient
    engine: AsyncEngine

    async def delete_account(self) -> httpx.Response:
        """Send the deletion of the account.

        Returns:
            The answer.
        """
        return await self.client.request(
            "DELETE",
            ME_PATH,
            json={"confirmation": "delete_my_account"},
            headers=self.header,
        )

    async def delete_letter(self) -> httpx.Response:
        """Send the deletion of the letter.

        Returns:
            The answer.
        """
        return await self.client.delete(
            f"{LETTERS_ROUTE_PATH}/{self.letter_id}", headers=self.header
        )

    async def upload_letter(self) -> httpx.Response:
        """Send a new letter with two pages.

        Returns:
            The answer.
        """
        return await self.client.post(
            LETTERS_ROUTE_PATH, files=TWO_PAGES, headers=with_upload_key(self.header)
        )

    async def start_export(self) -> httpx.Response:
        """Start a data export.

        Returns:
            The answer.
        """
        return await self.client.post(f"{ME_PATH}/data-exports", headers=self.header)

    async def change_address(self) -> httpx.Response:
        """Send a new address.

        Returns:
            The answer.
        """
        return await self.client.patch(ME_PATH, json=NEW_ADDRESS, headers=self.header)

    async def change_deadline(self) -> httpx.Response:
        """Send a new deadline, which also makes reminders.

        Returns:
            The answer.
        """
        return await self.client.patch(
            f"{LETTERS_ROUTE_PATH}/{self.letter_id}",
            json={"user_deadline": (NOW + timedelta(days=60)).date().isoformat()},
            headers=self.header,
        )

    async def count_rows(self, model: type[Letter | Reminder | DataExport]) -> int:
        """Count all rows of one table.

        Args:
            model: The table.

        Returns:
            The number of rows.
        """
        async with create_session_factory(self.engine)() as session:
            result = await session.execute(select(func.count()).select_from(model))
            return result.scalar_one()


@pytest.fixture
async def racing_user(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> RacingUser:
    """Save the user of the test and log this user in."""
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    user = build_user_with_encrypted_values(
        UserIdentity(
            first_name="Rahima", last_name="Begum", date_of_birth=date(1988, 3, 4)
        ),
        UserAddress(address_line="Altweg 1", postal_code="10115", city="Berlin"),
    )
    user.account_status = AccountStatus.ACTIVE
    user.profile_completed_at = NOW - timedelta(days=4)
    # The access check then writes nothing, so only our own locks can wait.
    user.last_login_at = NOW
    user_id = user.id
    await save_and_commit_rows(test_database_engine, user)
    await save_subscription_of_user(
        test_database_engine,
        user_id,
        SubscriptionStatus.TRIALING,
        {"transaction_limit": 9},
        current_period_start=NOW - timedelta(days=4),
        current_period_end=NOW + timedelta(days=10),
    )
    letter_id = await save_ready_letter(test_database_engine, user_id)
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("password", NOW - timedelta(minutes=1))]
    )
    return RacingUser(
        user_id=user_id,
        letter_id=letter_id,
        header=build_bearer_header(access_token),
        client=server_error_client,
        engine=test_database_engine,
    )


async def _wait_until_blocked(engine: AsyncEngine, work: asyncio.Future[Any]) -> None:
    # Work that ends before the other transaction has missed its lock.
    is_blocked = asyncio.create_task(wait_until_a_statement_waits(engine))
    await asyncio.wait({is_blocked, work}, return_when=asyncio.FIRST_COMPLETED)
    if work.done():
        is_blocked.cancel()
        await asyncio.wait({is_blocked})
    assert not work.done(), "The work did not wait for the other transaction."
    await is_blocked


@asynccontextmanager
async def _open_account_deletion(
    racing_user: RacingUser,
) -> AsyncIterator[AsyncSession]:
    # The database part of the deletion, without its commit.
    async with create_session_factory(racing_user.engine)() as session:
        await users_repository.lock_account(
            session, racing_user.user_id, is_shared=False
        )
        await users_repository.set_account_deleted(
            session,
            racing_user.user_id,
            NOW,
            identity_data_retained_until=NOW.date(),
        )
        await letters_service.delete_all_letters_of_user(session, racing_user.user_id)
        yield session


@pytest.mark.parametrize(
    "send_request",
    [
        RacingUser.upload_letter,
        RacingUser.start_export,
        RacingUser.change_address,
        RacingUser.change_deadline,
        RacingUser.delete_letter,
        RacingUser.delete_account,
    ],
    ids=["upload", "export", "address", "deadline", "delete_letter", "delete_account"],
)
async def test_nothing_is_saved_when_the_account_deletion_is_first(
    send_request: Callable[[RacingUser], Awaitable[httpx.Response]],
    racing_user: RacingUser,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
) -> None:
    allure.dynamic.story(RACE_STORY)

    # Act: the request has passed its access check and waits for the deletion.
    async with _open_account_deletion(racing_user) as session:
        request = asyncio.ensure_future(send_request(racing_user))
        await _wait_until_blocked(racing_user.engine, request)
        await session.commit()
    response = await request

    # Assert
    assert_problem(response, 403, "account_deleted", "Account deleted")
    assert await racing_user.count_rows(Letter) == 0
    assert await racing_user.count_rows(Reminder) == 0
    assert await racing_user.count_rows(DataExport) == 0
    assert storage_adapter.upload_count == 0
    assert task_sender.sent_tasks == []
    async with create_session_factory(racing_user.engine)() as session:
        user = await session.get_one(User, racing_user.user_id)
    assert user.address_line_encrypted is None
    assert user.city_encrypted is None


async def test_chat_question_finds_no_letter_when_the_deletion_is_first(
    racing_user: RacingUser, task_sender: RecordedTaskSender
) -> None:
    allure.dynamic.story("PRD H-04")

    # Act
    async with _open_account_deletion(racing_user) as session:
        request = asyncio.create_task(
            racing_user.client.post(
                f"{LETTERS_ROUTE_PATH}/{racing_user.letter_id}/reply/chat-messages",
                json={"message_text": "আমার প্রশ্ন"},
                headers=racing_user.header,
            )
        )
        await _wait_until_blocked(racing_user.engine, request)
        await session.commit()
    response = await request

    # Assert
    assert_problem(response, 404, "not_found", "Letter not found")
    assert task_sender.sent_tasks == []


async def test_account_deletion_finds_the_rows_of_an_upload_that_was_first(
    racing_user: RacingUser,
) -> None:
    allure.dynamic.story(RACE_STORY)

    # Arrange: the first step of an upload, without its commit.
    async with create_session_factory(racing_user.engine)() as session:
        await keep_account_open(session, racing_user.user_id)
        letter = build_letter(racing_user.user_id, LetterKind.UPLOADED)
        session.add(letter)
        await session.flush()
        page = build_letter_page(letter.id)
        page_path = page.storage_path
        session.add(page)
        await session.flush()

        # Act
        request = asyncio.create_task(racing_user.delete_account())
        await _wait_until_blocked(racing_user.engine, request)
        await session.commit()
    response = await request

    # Assert: the new letter is gone too, and its file is not forgotten.
    assert response.status_code == 204
    assert await racing_user.count_rows(Letter) == 0
    pending_files = await read_pending_files(racing_user.engine)
    assert ("letters", page_path) in pending_files
    assert len(pending_files) == 2


@pytest.mark.parametrize("is_delete_failing", [False, True], ids=["works", "fails"])
@pytest.mark.parametrize(
    "is_account_deleted", [True, False], ids=["delete_account", "delete_letter"]
)
async def test_no_file_stays_when_the_deletion_comes_between_two_files(
    is_account_deleted: bool,
    is_delete_failing: bool,
    racing_user: RacingUser,
    storage_adapter: ObservedStorageAdapter,
) -> None:
    allure.dynamic.story(LATE_FILE_STORY)

    # Arrange: the first page is stored when the deletion comes. The clean-up of
    # the upload may fail after that.
    deletion_statuses: list[int] = []

    async def delete_between_the_files() -> None:
        if storage_adapter.upload_count != 1:
            return
        if is_account_deleted:
            responses = [await racing_user.delete_account()]
        else:
            async with create_session_factory(racing_user.engine)() as session:
                letter_ids = await session.scalars(
                    select(Letter.id).where(Letter.id != racing_user.letter_id)
                )
            responses = [
                await racing_user.client.delete(
                    f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=racing_user.header
                )
                for letter_id in letter_ids
            ]
        deletion_statuses.extend(response.status_code for response in responses)
        storage_adapter.is_delete_failing = is_delete_failing

    storage_adapter.after_upload = delete_between_the_files

    # Act
    response = await racing_user.upload_letter()

    # Assert: the upload ends without a letter.
    assert deletion_statuses == [204]
    assert_problem(response, 404, "not_found", "Letter not found")
    assert await racing_user.count_rows(Letter) == (0 if is_account_deleted else 1)
    assert len(storage_adapter.files) == (2 if is_delete_failing else 0)

    # Assert: the job finds both files, also when one of them came later still.
    storage_adapter.is_delete_failing = False
    pending_paths = {path for _, path in await read_pending_files(racing_user.engine)}
    assert pending_paths >= {path for _, path in storage_adapter.files}
    await make_pending_files_older(racing_user.engine, timedelta(hours=2))
    await delete_pending_files(
        create_session_factory(racing_user.engine), storage_adapter
    )
    assert storage_adapter.files == {}
    assert await read_pending_files(racing_user.engine) == set()


async def test_failed_upload_is_deleted_once_more_after_an_hour(
    racing_user: RacingUser, storage_adapter: ObservedStorageAdapter
) -> None:
    allure.dynamic.story(LATE_FILE_STORY)

    # Arrange: a mistake after the first file ends the upload.
    async def fail() -> None:
        raise RuntimeError("An invented mistake.")

    storage_adapter.after_upload = fail

    # Act
    response = await racing_user.upload_letter()

    # Assert: the files are gone, and both paths wait for the second deletion.
    assert response.status_code == 500
    assert storage_adapter.files == {}
    pending_files = await read_pending_files(racing_user.engine)
    assert pending_files == {
        ("letters", path) for path in storage_adapter.deleted_paths
    }
    assert len(pending_files) == 2


async def test_letter_deletion_waits_for_a_deadline_and_removes_its_reminders(
    racing_user: RacingUser,
) -> None:
    allure.dynamic.story("PRD H-04")

    # Arrange: the deadline change holds the letter in an open transaction.
    async with create_session_factory(racing_user.engine)() as session:
        await users_repository.get_locked_notification_settings(
            session, racing_user.user_id, is_shared=True
        )
        await session.execute(
            update(Letter)
            .where(Letter.id == racing_user.letter_id)
            .values(user_deadline=NOW.date() + timedelta(days=60))
        )

        # Act
        request = asyncio.create_task(racing_user.delete_letter())
        await _wait_until_blocked(racing_user.engine, request)
        await session.commit()
    response = await request

    # Assert
    assert response.status_code == 204
    assert await racing_user.count_rows(Letter) == 0
    assert await racing_user.count_rows(Reminder) == 0


async def test_trial_command_gives_a_deleted_account_no_trial(
    racing_user: RacingUser,
) -> None:
    allure.dynamic.story("PRD A-10")

    # Act: the command lists the accounts while a deletion is not saved yet.
    async with create_session_factory(racing_user.engine)() as command_session:
        async with _open_account_deletion(racing_user) as session:
            listing = asyncio.create_task(
                users_repository.list_first_time_active_user_ids(command_session)
            )
            await _wait_until_blocked(racing_user.engine, listing)
            await session.commit()
        user_ids = await listing

    # Assert
    assert racing_user.user_id not in user_ids


async def test_two_deletions_of_two_letters_never_block_each_other(
    racing_user: RacingUser,
) -> None:
    allure.dynamic.story("MEMORY D-228")

    # Arrange
    letter_ids = [racing_user.letter_id]
    for _ in range(7):
        letter_ids.append(
            await save_ready_letter(racing_user.engine, racing_user.user_id)
        )

    # Act: all letters one by one, and the whole account beside them.
    responses = await asyncio.gather(
        *(
            racing_user.client.delete(
                f"{LETTERS_ROUTE_PATH}/{letter_id}", headers=racing_user.header
            )
            for letter_id in letter_ids
        ),
        racing_user.delete_account(),
    )

    # Assert: a deadlock would be a 500.
    assert responses[-1].status_code == 204
    assert {response.status_code for response in responses} <= {204, 403, 404}
    assert await racing_user.count_rows(Letter) == 0
    assert len(await read_pending_files(racing_user.engine)) == len(letter_ids)


async def test_deletion_never_waits_for_a_row_that_only_names_the_user(
    racing_user: RacingUser,
) -> None:
    allure.dynamic.story("MEMORY D-228")

    # Arrange: a worker saves its cost. Its foreign key holds the user row, and
    # it could wait for a letter afterwards.
    async with create_session_factory(racing_user.engine)() as session:
        await session.execute(
            text("SELECT 1 FROM users WHERE id = :user_id FOR KEY SHARE"),
            {"user_id": racing_user.user_id},
        )

        # Act
        request = asyncio.create_task(racing_user.delete_account())
        finished_requests, _ = await asyncio.wait({request}, timeout=5)
        await session.rollback()
    response = await request

    # Assert
    assert finished_requests == {request}
    assert response.status_code == 204


async def test_letter_deletion_finds_a_pdf_that_was_saved_just_before(
    racing_user: RacingUser,
) -> None:
    allure.dynamic.story("PRD H-04")

    # Arrange: a new version of the reply is saved, without its commit.
    async with create_session_factory(racing_user.engine)() as session:
        document = build_reply_document(racing_user.letter_id)
        pdf_path = document.pdf_storage_path
        session.add(document)
        await session.flush()

        # Act
        request = asyncio.create_task(racing_user.delete_letter())
        await _wait_until_blocked(racing_user.engine, request)
        await session.commit()
    response = await request

    # Assert
    assert response.status_code == 204
    assert ("replies", pdf_path) in await read_pending_files(racing_user.engine)


async def test_account_that_is_gone_since_the_check_gets_no_new_rows(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    # Act and assert: this error becomes a 401.
    with pytest.raises(InvalidTokenError):
        await keep_account_open(test_database_session, uuid4())


async def test_deletion_of_an_unknown_letter_changes_nothing(
    racing_user: RacingUser,
) -> None:
    allure.dynamic.story("API_DESIGN §2.3")

    response = await racing_user.client.delete(
        f"{LETTERS_ROUTE_PATH}/{uuid4()}", headers=racing_user.header
    )

    assert_problem(response, 404, "not_found", "Letter not found")
    assert await racing_user.count_rows(Letter) == 1
    assert await read_pending_files(racing_user.engine) == set()
