"""A random test: many uploads with keys, compared with a simple model.

The model knows nothing about databases. After each step the letters, the
transactions, the files and the sent tasks of the app must be those of the
model (API_DESIGN §4.5, MEMORY D-227).
"""

import asyncio
import random
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import timedelta
from uuid import UUID, uuid4

import allure
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.rate_limit import RateLimit
from app.features.letters import repository
from app.features.letters.models import Letter
from app.features.transactions.models import Transaction
from tests.support.form_requests import build_form, build_form_part
from tests.support.letter_requests import (
    build_other_server_process,
    save_letter_user,
    upload_to_application,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.uploaded_file_samples import JPEG_START

pytestmark = [allure.feature("letters"), allure.story("API_DESIGN §4.5")]

TWO_PAGES = build_form(build_form_part(JPEG_START), build_form_part(JPEG_START))
MONTHLY_LIMIT = 6
STEP_COUNT = 45

ACTIONS = (
    ["upload"] * 5
    + ["upload_three_times_at_once"] * 3
    + ["fail_the_storage", "fail_the_storage_and_the_clean_up"] * 2
    + ["delete_a_letter", "kill_an_upload", "upload_while_one_runs"]
)


@dataclass
class _UserModel:
    """What one user should have.

    Attributes:
        header: The login header of this user.
        letter_id_by_key: The complete letters that still have their key.
        dead_keys: The keys whose server died before all files were stored.
        letters_without_key: The number of letters of dead or failed uploads.
        started_count: The letters that count for the month.
        failed_count: The uploads that count no more.
    """

    header: dict[str, str]
    letter_id_by_key: dict[UUID, str] = field(default_factory=dict)
    dead_keys: set[UUID] = field(default_factory=set)
    letters_without_key: int = 0
    started_count: int = 0
    failed_count: int = 0

    def take_dead_key(self, upload_key: UUID) -> None:
        """A new upload has taken the key from a dead one."""
        if upload_key in self.dead_keys:
            self.dead_keys.remove(upload_key)
            self.letters_without_key += 1


@dataclass
class _ModelTest:
    """The app beside its model."""

    applications: list[FastAPI]
    engine: AsyncEngine
    storage_adapter: ObservedStorageAdapter
    task_sender: RecordedTaskSender
    random_source: random.Random
    users: dict[UUID, _UserModel]
    # The keys are the same for all users, so they meet all the time.
    keys: list[UUID]
    file_count: int = 0
    task_count: int = 0

    async def run_action(self, action: str) -> None:
        """Do one random step in the app and in the model."""
        user = self.random_source.choice(list(self.users.values()))
        upload_key = self.random_source.choice(self.keys)
        if action == "upload":
            await self._upload(user, upload_key, request_count=1)
        elif action == "upload_three_times_at_once":
            await self._upload(user, upload_key, request_count=3)
        elif action == "fail_the_storage":
            await self._upload_with_failing_storage(user, upload_key, False)
        elif action == "fail_the_storage_and_the_clean_up":
            await self._upload_with_failing_storage(user, upload_key, True)
        elif user.letter_id_by_key:
            # The other steps need a complete letter.
            upload_key = self.random_source.choice(list(user.letter_id_by_key))
            if action == "delete_a_letter":
                await self._delete_letter(user, upload_key)
            elif action == "kill_an_upload":
                await self._kill_upload(user, upload_key)
            else:
                await self._upload_while_one_runs(user, upload_key)

    async def _send(
        self, user: _UserModel, upload_key: UUID, request_count: int = 1
    ) -> list[tuple[int, str | None]]:
        applications = self.random_source.sample(self.applications, request_count)
        responses = await asyncio.gather(
            *[
                upload_to_application(application, user.header, upload_key, TWO_PAGES)
                for application in applications
            ]
        )
        return [
            (response.status_code, response.json().get("id")) for response in responses
        ]

    async def _upload(
        self, user: _UserModel, upload_key: UUID, request_count: int
    ) -> None:
        known_id = user.letter_id_by_key.get(upload_key)
        answers = await self._send(user, upload_key, request_count)

        if known_id is not None:
            assert answers == [(202, known_id)] * request_count
            return
        if user.started_count >= MONTHLY_LIMIT:
            assert answers == [(403, None)] * request_count
            return
        letter_ids = {letter_id for status, letter_id in answers if status == 202}
        assert {status for status, _ in answers} <= {202, 429}
        assert len(letter_ids) == 1
        user.take_dead_key(upload_key)
        user.letter_id_by_key[upload_key] = str(letter_ids.pop())
        user.started_count += 1
        self.file_count += 2
        self.task_count += 1

    async def _upload_with_failing_storage(
        self, user: _UserModel, upload_key: UUID, is_clean_up_failing: bool
    ) -> None:
        stored_before = self.storage_adapter.upload_count

        async def _fail_after_the_second_file() -> None:
            if self.storage_adapter.upload_count == stored_before + 2:
                raise TimeoutError

        self.storage_adapter.after_upload = _fail_after_the_second_file
        self.storage_adapter.is_delete_failing = is_clean_up_failing
        [(status, letter_id)] = await self._send(user, upload_key)
        self.storage_adapter.after_upload = None
        self.storage_adapter.is_delete_failing = False

        known_id = user.letter_id_by_key.get(upload_key)
        if known_id is not None:
            assert (status, letter_id) == (202, known_id)
        elif user.started_count >= MONTHLY_LIMIT:
            assert status == 403
        else:
            assert status == 503
            user.take_dead_key(upload_key)
            if is_clean_up_failing:
                user.letters_without_key += 1
                user.started_count += 1
                self.file_count += 2
            else:
                user.failed_count += 1

    async def _delete_letter(self, user: _UserModel, upload_key: UUID) -> None:
        # The files are not part of this test; the row and its key are.
        letter_id = user.letter_id_by_key.pop(upload_key)
        async with create_session_factory(self.engine).begin() as session:
            await repository.delete_letter(session, UUID(letter_id))

    async def _kill_upload(self, user: _UserModel, upload_key: UUID) -> None:
        letter_id = user.letter_id_by_key.pop(upload_key)
        user.dead_keys.add(upload_key)
        await self._change_letter(
            letter_id, files_stored_at=None, created_at=func.now() - timedelta(hours=1)
        )

    async def _upload_while_one_runs(self, user: _UserModel, upload_key: UUID) -> None:
        letter_id = user.letter_id_by_key[upload_key]
        await self._change_letter(letter_id, files_stored_at=None)
        assert await self._send(user, upload_key) == [(429, None)]
        await self._change_letter(letter_id, files_stored_at=func.now())

    async def _change_letter(self, letter_id: str, **values: object) -> None:
        async with create_session_factory(self.engine).begin() as session:
            await session.execute(
                update(Letter).where(Letter.id == UUID(letter_id)).values(**values)
            )

    async def compare(self) -> None:
        """Check that the app has exactly what the model has."""
        async with create_session_factory(self.engine)() as session:
            letters = (await session.scalars(select(Letter))).all()
            transactions = (await session.scalars(select(Transaction))).all()

        for user_id, user in self.users.items():
            own_letters = [letter for letter in letters if letter.user_id == user_id]
            complete_letters = {
                letter.upload_key: str(letter.id)
                for letter in own_letters
                if letter.upload_key is not None and letter.files_stored_at is not None
            }
            dead_keys = {
                letter.upload_key
                for letter in own_letters
                if letter.upload_key is not None and letter.files_stored_at is None
            }
            letters_without_key = [
                letter for letter in own_letters if letter.upload_key is None
            ]
            assert complete_letters == user.letter_id_by_key
            assert dead_keys == user.dead_keys
            assert len(letters_without_key) == user.letters_without_key

            statuses = Counter(
                transaction.transaction_status
                for transaction in transactions
                if transaction.user_id == user_id
            )
            assert statuses["started"] == user.started_count
            assert statuses["failed"] == user.failed_count
            assert statuses.total() == user.started_count + user.failed_count
        assert len(self.storage_adapter.files) == self.file_count
        assert len(self.task_sender.sent_tasks) == self.task_count


@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_random_uploads_leave_exactly_what_the_model_has(
    seed: int,
    access_level_application: FastAPI,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
) -> None:
    # Arrange: three server processes, three users and four keys.
    access_level_application.state.rate_limit_groups = replace(
        access_level_application.state.rate_limit_groups,
        upload=RateLimit(
            name="upload",
            limit=1000,
            window_seconds=3600,
            allow_requests_when_store_unavailable=False,
        ),
    )
    users = {}
    for _ in range(3):
        user_id, header = await save_letter_user(
            test_database_engine, signing_key, transaction_limit=MONTHLY_LIMIT
        )
        users[user_id] = _UserModel(header)
    random_source = random.Random(seed)  # noqa: S311  (test data, no secret)
    model_test = _ModelTest(
        [
            access_level_application,
            build_other_server_process(access_level_application),
            build_other_server_process(access_level_application),
        ],
        test_database_engine,
        storage_adapter,
        task_sender,
        random_source,
        users,
        [uuid4() for _ in range(4)],
    )

    # Act and assert: first nothing, then after every single step.
    await model_test.compare()
    for _ in range(STEP_COUNT):
        await model_test.run_action(random_source.choice(ACTIONS))
        await model_test.compare()

    # Assert: the steps were not all refused.
    assert task_sender.sent_tasks != []
