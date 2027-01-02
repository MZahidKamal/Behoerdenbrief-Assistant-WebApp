"""Task tests: what is left after a deletion (PRD H-04, H-05, ARCHITECTURE §7.10).

The services, the tasks and the database are real. Only the storage, the login
service and the clock are test ones. All texts are invented (SECURITY §16a).
"""

import asyncio
import json
import logging
from datetime import timedelta
from functools import partial
from typing import Any, Final
from uuid import UUID, uuid4

import allure
import pytest
from celery import states
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.database_models  # noqa: F401
from app.core.database import Base, commit_and_run_after_commit_callbacks
from app.core.identity_data_retention import IdentityDataRetention
from app.core.security import MfaLevel, VerifiedAccessToken
from app.features.file_deletion import tasks as file_deletion_tasks
from app.features.letters import service as letters_service
from app.features.letters.models import Letter
from app.features.users import account_deletion_service, data_export_service
from app.features.users import repository as users_repository
from app.features.users import tasks as users_tasks
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.integrations.authentication.base import AuthenticationServiceUnavailableError
from app.integrations.authentication.fake import (
    FakeAuthenticationAdapter,
    FakeAuthenticationUser,
)
from tests.factories.reminders import build_reminder
from tests.support.allure_stories import story
from tests.support.data_exports import (
    EXPORT_TIME,
    DataExportWorld,
    install_data_export_world,
    save_complete_account,
    save_empty_account,
    save_foreign_account,
    save_letter_with_pages,
)
from tests.support.push_subscription_rows import (
    build_browser_target,
    build_push_subscription,
)
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("users")]

DELETION_STORY = "PRD H-05"
TABLES_STORY = "DATA_MODEL §4"
LOGIN_STORY = "ARCHITECTURE §7.10"

# The rows of the user go away with the letters.
DELETED_TABLES: Final = {
    "letters",
    "letter_pages",
    "letter_explanations",
    "letter_header_versions",
    "letter_translations",
    "letter_chat_messages",
    "reply_previews",
    "reply_documents",
    "reminders",
    "user_authority_cases",
    "letter_cases",
    "case_reference_numbers",
    "case_contact_versions",
}

# These rows go away only with the account.
TABLES_DELETED_WITH_THE_ACCOUNT: Final = {"push_subscriptions"}

# Every table here needs a reason. Only the owner of the project may add one.
KEPT_TABLES: Final = {
    "users": "The identity stays for the legal period. The address goes away.",
    "transactions": "The proof of the use. It loses its letter.",
    "token_usages": "Costs of a transaction, without a text of the letter.",
    "llm_tool_calls": "Internal work of the AI, without a text of the letter.",
    "subscriptions": "The history of the plan, for the invoices.",
    "invoices": "The law says how long they stay.",
    "data_exports": "Only the state. The export has ended.",
    "data_export_files": "Until the hourly job has deleted the files once more.",
    "pending_file_deletions": "Until the files are gone, for at least one hour.",
    "reactivation_codes": "Only a deleted account has one, so none exists yet.",
    "admin_audit_logs": "Actions of the admins must stay provable.",
}

# These rows never belong to a user.
TABLES_WITHOUT_A_USER: Final = {
    "authorities": "Public offices.",
    "knowledge_sources": "Public documents.",
    "knowledge_chunks": "Public documents.",
    "plans": "Offers of the app.",
    "plan_prices": "Offers of the app.",
    "stripe_events": "Only ids of events, against a second run.",
    "application_settings": "Settings of the app.",
    "seed_records": "Which entries of our own seed file came in once.",
    "mcp_access_tokens": "Access of partners, made only by admins.",
    "shared_identity_permissions": (
        "For an email before the account exists. The hourly job deletes it."
    ),
}

Rows = dict[str, list[dict[str, Any]]]


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> DataExportWorld:
    """Put the test storage and clock around the real tasks."""
    export_world = install_data_export_world(
        monkeypatch, worker_runtime_on_test_database
    )
    monkeypatch.setattr(
        file_deletion_tasks,
        "build_storage_adapter",
        lambda _settings: export_world.storage,
    )
    return export_world


@pytest.fixture
def login_service(monkeypatch: pytest.MonkeyPatch) -> FakeAuthenticationAdapter:
    """Replace Supabase Auth in the job."""
    adapter = FakeAuthenticationAdapter()
    monkeypatch.setattr(
        users_tasks, "build_authentication_adapter", lambda _settings: adapter
    )
    return adapter


def _add_login(adapter: FakeAuthenticationAdapter, user_id: UUID) -> None:
    adapter.users[user_id] = FakeAuthenticationUser(
        email=f"{user_id}@example.test",
        password=SecretStr("an invented password"),
        is_email_confirmed=True,
        is_enabled=True,
    )


def _build_access_token(user_id: UUID) -> VerifiedAccessToken:
    login_time = EXPORT_TIME - timedelta(minutes=1)
    return VerifiedAccessToken(
        user_id=user_id,
        session_id=uuid4(),
        mfa_level=MfaLevel.SINGLE_FACTOR,
        authentication_methods=(),
        session_started_at=login_time,
        password_authenticated_at=login_time,
        expires_at=EXPORT_TIME + timedelta(hours=1),
    )


async def _delete_account(
    world: DataExportWorld,
    session: AsyncSession,
    user_id: UUID,
    login_service: FakeAuthenticationAdapter,
) -> None:
    # As a request does it: the outside work runs right after the commit.
    await account_deletion_service.delete_account(
        session,
        access_token=_build_access_token(user_id),
        raw_access_token=SecretStr("an invented token"),
        session_factory=async_sessionmaker(session.bind),
        authentication_adapter=login_service,
        storage_adapter=world.storage,
        task_sender=RecordedTaskSender(),
        identity_data_retention=IdentityDataRetention(
            years_after_invoice=8, days_after_deletion=90
        ),
        clock=world.clock,
    )
    await commit_and_run_after_commit_callbacks(session)


def _delete_every_letter(world: DataExportWorld, user_id: UUID) -> None:
    async def list_letter_ids(session: AsyncSession) -> list[UUID]:
        return list(
            await session.scalars(select(Letter.id).where(Letter.user_id == user_id))
        )

    async def delete_letter(session: AsyncSession, letter_id: UUID) -> None:
        await letters_service.delete_letter(
            session,
            user_id=user_id,
            letter_id=letter_id,
            storage_adapter=world.storage,
            task_sender=RecordedTaskSender(),
            clock=world.clock,
        )
        await commit_and_run_after_commit_callbacks(session)

    # One session for each letter, as each request has its own.
    for letter_id in world.use_database(list_letter_ids):
        world.use_database(partial(delete_letter, letter_id=letter_id))


def _read_all_rows(world: DataExportWorld) -> Rows:
    async def read(session: AsyncSession) -> Rows:
        rows: Rows = {}
        for table_name in Base.metadata.tables:
            result = await session.scalars(
                text(f'SELECT to_jsonb(t) FROM public."{table_name}" AS t')  # noqa: S608
            )
            rows[table_name] = list(result)
        return rows

    return world.use_database(read)


def _make_waiting_work_older(world: DataExportWorld) -> None:
    async def change(session: AsyncSession) -> None:
        await session.execute(
            text(
                "UPDATE pending_file_deletions "
                "SET created_at = created_at - interval '2 hours'"
            )
        )

    world.use_database(change)


def _collect_values_of_letters(rows: Rows, kept_rows: Rows) -> set[str]:
    # Every id, place and encrypted text that only the deleted rows had.
    return {
        value
        for table_name in DELETED_TABLES
        for row in rows[table_name]
        if row not in kept_rows[table_name]
        for name, value in row.items()
        if value is not None
        and (
            name.endswith(("_encrypted", "storage_path")) or name in ("id", "letter_id")
        )
    }


@story(TABLES_STORY)
def test_every_table_is_deleted_or_kept_for_a_reason() -> None:
    """A new table fails here until somebody has decided about it."""
    groups = (
        DELETED_TABLES,
        TABLES_DELETED_WITH_THE_ACCOUNT,
        set(KEPT_TABLES),
        set(TABLES_WITHOUT_A_USER),
    )

    assert set(Base.metadata.tables) == set().union(*groups)
    assert sum(len(group) for group in groups) == len(Base.metadata.tables)


def _save_push_devices(world: DataExportWorld, user_id: UUID, *names: str) -> None:
    async def save(session: AsyncSession) -> None:
        session.add_all(
            build_push_subscription(user_id, build_browser_target(name))
            for name in names
        )
        await session.flush()

    world.use_database(save)


@story("MEMORY D-377")
@pytest.mark.parametrize(
    "is_account_deleted", [True, False], ids=["account", "every_letter"]
)
def test_the_browsers_go_only_with_the_account(
    is_account_deleted: bool,
    world: DataExportWorld,
    login_service: FakeAuthenticationAdapter,
) -> None:
    """Push stays on after a deleted letter, and another user keeps the browser."""
    foreign_user_id = save_foreign_account(world)
    _save_push_devices(world, foreign_user_id, "foreign")
    foreign_rows = _read_all_rows(world)["push_subscriptions"]
    user_id = save_complete_account(world)
    _save_push_devices(world, user_id, "phone", "laptop")
    old_rows = _read_all_rows(world)["push_subscriptions"]

    if is_account_deleted:
        world.use_database(
            lambda session: _delete_account(world, session, user_id, login_service)
        )
    else:
        _delete_every_letter(world, user_id)

    expected_rows = foreign_rows if is_account_deleted else old_rows
    is_as_expected = _read_all_rows(world)["push_subscriptions"] == expected_rows
    assert len(old_rows) == 3
    assert is_as_expected


@story("MEMORY D-377")
def test_a_failed_deletion_of_the_account_keeps_the_browsers(
    world: DataExportWorld,
    login_service: FakeAuthenticationAdapter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The browsers go in the same transaction as the account, or not at all."""
    user_id = save_complete_account(world)
    _save_push_devices(world, user_id, "phone")
    old_rows = _read_all_rows(world)

    async def fail(*_arguments: object, **_values: object) -> None:
        raise RuntimeError("an invented error")

    monkeypatch.setattr(data_export_service, "end_all_exports_of_user", fail)
    with pytest.raises(RuntimeError, match="an invented error"):
        world.use_database(
            lambda session: _delete_account(world, session, user_id, login_service)
        )

    is_unchanged = _read_all_rows(world) == old_rows
    assert is_unchanged


@story(DELETION_STORY)
@pytest.mark.parametrize(
    "is_account_deleted", [True, False], ids=["account", "every_letter"]
)
def test_nothing_of_the_letters_is_left(
    is_account_deleted: bool,
    world: DataExportWorld,
    login_service: FakeAuthenticationAdapter,
) -> None:
    """The user has everything that exists, and another user stays the same."""
    # Arrange: the other user comes first, so every row until here must stay.
    save_foreign_account(world)
    foreign_rows = _read_all_rows(world)
    foreign_files = dict(world.storage.files)

    user_id = save_complete_account(world)

    async def add_reminder(session: AsyncSession) -> None:
        letter_id = await session.scalar(
            select(Letter.id).where(
                Letter.user_id == user_id, Letter.user_deadline.is_not(None)
            )
        )
        assert letter_id is not None
        session.add(build_reminder(letter_id, user_id))

    world.use_database(add_reminder)
    world.run_export(world.add_export(user_id))
    old_rows = _read_all_rows(world)
    values_of_letters = _collect_values_of_letters(old_rows, foreign_rows)

    # Arrange: the test sees something in every table that must become empty.
    for table_name in DELETED_TABLES:
        assert len(old_rows[table_name]) > len(foreign_rows[table_name]), table_name
    assert len(world.list_export_files()) == 1

    # Act
    if is_account_deleted:
        world.use_database(
            lambda session: _delete_account(world, session, user_id, login_service)
        )
    else:
        _delete_every_letter(world, user_id)
    new_rows = _read_all_rows(world)

    # Assert: only the rows of the other user are left in these tables.
    for table_name in DELETED_TABLES:
        assert new_rows[table_name] == foreign_rows[table_name], table_name
    # The places of the files wait in one table and are nowhere else.
    waiting_rows = new_rows.pop("pending_file_deletions")
    dumped_rows = json.dumps(new_rows, ensure_ascii=False)
    assert not [value for value in values_of_letters if value in dumped_rows]
    assert {row["storage_path"] for row in waiting_rows} == {
        path
        for bucket, path in world.storage.files
        if (bucket, path) not in foreign_files
    }
    assert world.list_export_files() == set()

    # Assert: the kept rows of the user are the same, but without their letter.
    for table_name in ("subscriptions", "invoices", "token_usages"):
        assert new_rows[table_name] == old_rows[table_name], table_name
    old_transactions = {row["id"]: row for row in old_rows["transactions"]}
    for row in new_rows["transactions"]:
        old_row = old_transactions.pop(row["id"])
        if row["user_id"] == str(user_id):
            old_row = old_row | {"letter_id": None, "updated_at": row["updated_at"]}
        assert row == old_row
    assert old_transactions == {}
    [user_row] = [row for row in new_rows["users"] if row["id"] == str(user_id)]
    assert user_row["email"] == "juergen.gross@example.test"
    assert (user_row["city_encrypted"] is None) == is_account_deleted

    # Act: the job runs now, and once more after an hour.
    file_deletion_tasks.delete_pending_files.apply(throw=True)
    assert world.storage.files == foreign_files
    _make_waiting_work_older(world)
    file_deletion_tasks.delete_pending_files.apply(throw=True)

    # Assert: not even a place is left, and the other user is as before.
    final_rows = _read_all_rows(world)
    assert final_rows["pending_file_deletions"] == []
    dumped_rows = json.dumps(final_rows, ensure_ascii=False)
    assert not [value for value in values_of_letters if value in dumped_rows]
    assert world.storage.files == foreign_files
    for table_name, rows in foreign_rows.items():
        for row in rows:
            assert row in final_rows[table_name], table_name


@story("PRD H-06")
def test_an_export_that_is_being_built_never_becomes_ready(
    world: DataExportWorld, login_service: FakeAuthenticationAdapter
) -> None:
    """The account is deleted after the first file of the export."""
    user_id = save_empty_account(world, account_status=AccountStatus.ACTIVE)
    save_letter_with_pages(world, user_id, {1: b"\xff\xd8 invented"})
    export_id = world.add_export(user_id)

    async def delete_meanwhile() -> None:
        world.storage.after_upload = None
        await use_own_session(
            world.database_url,
            lambda session: _delete_account(world, session, user_id, login_service),
        )

    world.storage.after_upload = delete_meanwhile

    world.run_export(export_id)

    data_export, _ = world.read_export(export_id)
    assert data_export is not None
    assert data_export.export_status == "expired"
    assert world.list_export_files() == set()


class _LoginServiceWithOneProblem(FakeAuthenticationAdapter):
    """Fails for one user and works for all others."""

    def __init__(self, failing_user_id: UUID) -> None:
        super().__init__()
        self.failing_user_id = failing_user_id
        self.disabled_user_ids: list[UUID] = []

    async def disable_user(self, user_id: UUID) -> None:
        """Disable a user, but never the one with the problem.

        Args:
            user_id: The user.

        Raises:
            AuthenticationServiceUnavailableError: It is the one user.
        """
        self.disabled_user_ids.append(user_id)
        if user_id == self.failing_user_id:
            raise AuthenticationServiceUnavailableError("An invented problem.")
        await super().disable_user(user_id)


def _read_disabled_logins(world: DataExportWorld) -> set[UUID]:
    async def read(session: AsyncSession) -> set[UUID]:
        return set(
            await session.scalars(
                select(User.id).where(User.login_disabled_at.is_not(None))
            )
        )

    return world.use_database(read)


def _save_deleted_account(world: DataExportWorld, days_ago: int = 1) -> UUID:
    return save_empty_account(
        world,
        account_status=AccountStatus.DELETED,
        deleted_at=EXPORT_TIME - timedelta(days=days_ago),
    )


@story(LOGIN_STORY)
def test_the_job_disables_a_login_that_could_not_be_disabled_at_once(
    world: DataExportWorld,
    login_service: FakeAuthenticationAdapter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Supabase Auth was down during the deletion and works again later."""
    user_id = save_empty_account(world, account_status=AccountStatus.ACTIVE)
    active_user_id = save_empty_account(world, account_status=AccountStatus.ACTIVE)
    _add_login(login_service, user_id)
    _add_login(login_service, active_user_id)
    login_service.is_unavailable = True
    world.use_database(
        lambda session: _delete_account(world, session, user_id, login_service)
    )
    users_tasks.disable_logins_of_deleted_accounts.apply(throw=True)
    assert _read_disabled_logins(world) == set()
    assert login_service.users[user_id].is_enabled

    login_service.is_unavailable = False
    with caplog.at_level(logging.DEBUG, logger="app"):
        users_tasks.disable_logins_of_deleted_accounts.apply(throw=True)

    assert not login_service.users[user_id].is_enabled
    assert login_service.users[active_user_id].is_enabled
    assert _read_disabled_logins(world) == {user_id}
    assert str(user_id) not in "".join(str(vars(record)) for record in caplog.records)

    # A login that is disabled already is never touched again.
    login_service.users[user_id].is_enabled = True
    users_tasks.disable_logins_of_deleted_accounts.apply(throw=True)
    assert login_service.users[user_id].is_enabled


@story(LOGIN_STORY)
def test_one_problem_does_not_hold_up_the_accounts_after_it(
    world: DataExportWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The oldest deletion comes first and fails."""
    failing_user_id = _save_deleted_account(world, days_ago=3)
    second_user_id = _save_deleted_account(world, days_ago=2)
    # Supabase Auth has no user for the last one, which counts as done.
    unknown_user_id = _save_deleted_account(world, days_ago=1)
    adapter = _LoginServiceWithOneProblem(failing_user_id)
    _add_login(adapter, second_user_id)
    monkeypatch.setattr(
        users_tasks, "build_authentication_adapter", lambda _settings: adapter
    )

    users_tasks.disable_logins_of_deleted_accounts.apply(throw=True)

    assert adapter.disabled_user_ids == [
        failing_user_id,
        second_user_id,
        unknown_user_id,
    ]
    assert _read_disabled_logins(world) == {second_user_id, unknown_user_id}


@story("MEMORY D-284")
def test_a_run_that_ended_in_the_middle_is_done_by_the_next_run(
    world: DataExportWorld,
    login_service: FakeAuthenticationAdapter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second login is disabled, but the account does not say so yet."""
    user_ids = [_save_deleted_account(world, days_ago=days) for days in (3, 2, 1)]
    for user_id in user_ids:
        _add_login(login_service, user_id)
    disable_user = login_service.disable_user

    async def end_at_second_login(user_id: UUID) -> None:
        await disable_user(user_id)
        if user_id == user_ids[1]:
            raise RuntimeError("The run ends here.")

    with monkeypatch.context() as broken_run:
        broken_run.setattr(login_service, "disable_user", end_at_second_login)
        with pytest.raises(RuntimeError, match="The run ends here"):
            users_tasks.disable_logins_of_deleted_accounts.apply(throw=True)
    assert user_ids[1] not in _read_disabled_logins(world)
    assert login_service.users[user_ids[2]].is_enabled

    users_tasks.disable_logins_of_deleted_accounts.apply(throw=True)

    assert _read_disabled_logins(world) == set(user_ids)
    assert not [one for one in user_ids if login_service.users[one].is_enabled]


@story(LOGIN_STORY)
def test_the_job_never_works_against_a_reactivation(
    world: DataExportWorld, login_service: FakeAuthenticationAdapter
) -> None:
    """Another transaction holds the account and makes it active again."""
    user_id = _save_deleted_account(world)
    _add_login(login_service, user_id)

    async def reactivate(session: AsyncSession) -> None:
        await users_repository.lock_account(session, user_id, is_shared=False)
        result = await asyncio.to_thread(
            users_tasks.disable_logins_of_deleted_accounts.apply
        )
        job_states.append(result.state)

    job_states: list[str] = []
    world.use_database(reactivate)

    assert login_service.users[user_id].is_enabled
    assert _read_disabled_logins(world) == set()
    assert job_states == [states.SUCCESS]
