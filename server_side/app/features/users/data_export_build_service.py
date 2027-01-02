"""Build the ZIP files of a data export (PRD H-06, MEMORY D-371).

A module of its own: it asks `letters` and `replies` for their data, and both
import `users/service.py`. Nothing in `users` may import this module except
`tasks.py`.

How no file stays behind: the row with the place of a file is committed before
the file is stored. So every stored file has a row, whatever happens to the
worker.

- An error or the time limit: this run deletes its files itself.
- A worker that dies: the next start reads the rows and deletes those files.
- No next start, or the storage was down: the hourly job reads the rows.
- Somebody ends the export or deletes the account meanwhile: this run notices it
  before its next file and at its end, and deletes its files itself.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.background_work import BackgroundWorkStoppedError, WorkStopReason
from app.core.data_export_content import ExportedFile, build_json_file
from app.core.database import open_own_transaction, open_read_only_snapshot
from app.core.date_and_time import Clock, get_berlin_calendar_day
from app.core.encryption import EncryptionKeys
from app.core.exceptions import TemporaryError
from app.core.file_storage import (
    build_personal_file_path,
    read_encrypted_file,
    store_encrypted_file_at_path,
)
from app.features.billing.export_service import read_billing_for_export
from app.features.cases.export_service import read_cases_for_export
from app.features.letters import export_service as letters_export_service
from app.features.letters.export_service import LetterForExport
from app.features.notifications.export_service import read_push_devices_for_export
from app.features.replies.export_service import read_reply_for_export
from app.features.transactions.export_service import read_transactions_for_export
from app.features.users import data_export_repository as repository
from app.features.users import repository as users_repository
from app.features.users.constants import MAXIMUM_DATA_EXPORT_PART_BYTES
from app.features.users.data_export_archive import DataExportArchive
from app.features.users.data_export_readme import build_readme
from app.features.users.data_export_service import (
    delete_files,
    delete_files_after_commit,
)
from app.features.users.repository import DecryptedUser
from app.integrations.storage.base import (
    StorageAdapter,
    StorageBucket,
    StorageFileNotFoundError,
)

logger = logging.getLogger(__name__)

# Nobody holds the row of an open export for long.
_LOCK_TIMEOUT: Final = timedelta(seconds=5)

# After its time limit, a task has 10 seconds for the clean-up (MEMORY D-271).
_CLEAN_UP_TIMEOUT_SECONDS: Final = 8.0


class ExportedDataChangedError(TemporaryError):
    """A letter or a file went away while the export was built.

    The export could hold a deleted letter (PRD H-04), so it is thrown away and
    built again from the start.
    """


@dataclass(frozen=True, kw_only=True)
class DataExportTools:
    """The outside parts of the work.

    Attributes:
        session_factory: Gives short transactions of their own.
        storage_adapter: Reads the files of the user and stores the ZIP files.
        encryption_keys: The keys for all texts and files.
        clock: Gives the day in the README and the end time.
        kept_for: How long the user can download a ready export.
        maximum_part_bytes: The largest ZIP file before the encryption.
    """

    session_factory: async_sessionmaker[AsyncSession]
    storage_adapter: StorageAdapter
    encryption_keys: EncryptionKeys
    clock: Clock
    kept_for: timedelta
    maximum_part_bytes: int = MAXIMUM_DATA_EXPORT_PART_BYTES


async def export_user_data(
    database_session: AsyncSession, data_export_id: UUID, *, tools: DataExportTools
) -> None:
    """Build all ZIP files of one export and set it to ready.

    Args:
        database_session: The session of the task. It changes the export only at
            the end.
        data_export_id: The export, whose work was just claimed.
        tools: The outside parts.

    Raises:
        BackgroundWorkStoppedError: Somebody has ended the export meanwhile.
        ExportedDataChangedError: A letter or a file went away meanwhile.
        StorageAdapterError: The storage did not answer or refused a file.
        DecryptionFailedError: A stored text or file cannot be read.
    """
    user_id = await repository.find_export_owner(database_session, data_export_id)
    if user_id is None:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)
    await _delete_files_of_earlier_start(database_session, data_export_id, tools)

    run = _ExportRun(user_id=user_id, data_export_id=data_export_id, tools=tools)
    try:
        part_count = await run.build_parts()
        await _finish_export(database_session, run, part_count)
    except BaseException:
        # `BaseException`: the time limit cancels this function. The rows stay,
        # so the next start or the hourly job tries it again.
        await run.delete_own_files()
        raise


async def _delete_files_of_earlier_start(
    database_session: AsyncSession, data_export_id: UUID, tools: DataExportTools
) -> None:
    storage_paths = await repository.list_storage_paths(
        database_session, [data_export_id]
    )
    if not storage_paths:
        return
    # An error of the storage ends this start. The rows are still there.
    await tools.storage_adapter.delete_files(StorageBucket.EXPORTS, storage_paths)
    async with open_own_transaction(
        tools.session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as own_session:
        await repository.delete_file_rows(own_session, storage_paths)


async def _finish_export(
    database_session: AsyncSession, run: _ExportRun, part_count: int
) -> None:
    # The letters come before the exports in the lock order (MEMORY D-228). From
    # here on nobody can delete one of them before this transaction ends.
    tools = run.tools
    if not await letters_export_service.are_all_letters_kept(
        database_session, user_id=run.user_id, letter_ids=run.exported_letter_ids
    ):
        raise ExportedDataChangedError("A letter was deleted during its export.")

    await repository.lock_exports_of_user(database_session, run.user_id)
    if not await repository.keep_running_export(database_session, run.data_export_id):
        raise BackgroundWorkStoppedError(WorkStopReason.WORK_ENDED)

    # One user never has many copies of the same data.
    now = tools.clock.now()
    older_export_ids = await repository.end_ready_exports_of_user(
        database_session, run.user_id, now=now
    )
    await repository.set_export_ready(
        database_session,
        run.data_export_id,
        part_count=part_count,
        expires_at=now + tools.kept_for,
    )
    await delete_files_after_commit(
        database_session, older_export_ids, tools.storage_adapter
    )
    logger.info(
        "A data export was built",
        extra={
            "part_count": part_count,
            "letter_count": len(run.exported_letter_ids),
        },
    )


class _ExportRun:
    """One start of the work: what it has exported and stored until now."""

    def __init__(
        self, *, user_id: UUID, data_export_id: UUID, tools: DataExportTools
    ) -> None:
        self.user_id = user_id
        self.data_export_id = data_export_id
        self.tools = tools
        self.exported_letter_ids: list[UUID] = []
        self._own_storage_paths: list[str] = []

    async def build_parts(self) -> int:
        """Read everything and store it part by part.

        The newest letter comes first and the account comes last. The part that
        is built last becomes part 1. So part 1 has the README, the account and
        the first letters.

        Returns:
            The number of parts.
        """
        created_at = self.tools.clock.now()
        archive = DataExportArchive(
            self._store_part,
            maximum_part_bytes=self.tools.maximum_part_bytes,
            created_at=created_at,
        )
        async with open_read_only_snapshot(self.tools.session_factory) as session:
            letters = await letters_export_service.list_letters_for_export(
                session, self.user_id
            )
        for letter_number in range(len(letters), 0, -1):
            archive.start_group()
            await self._add_letter(archive, letter_number, letters[letter_number - 1])

        archive.start_group()
        await self._add_account(archive)
        created_on = get_berlin_calendar_day(created_at)
        return await archive.finish(
            lambda part_count: build_readme(
                created_on=created_on, part_count=part_count
            )
        )

    async def delete_own_files(self) -> None:
        """Delete all files of this run, as well as it works in a short time."""
        if not self._own_storage_paths:
            return
        try:
            async with asyncio.timeout(_CLEAN_UP_TIMEOUT_SECONDS):
                await delete_files(self.tools.storage_adapter, self._own_storage_paths)
        except TimeoutError:
            logger.warning("The clean-up of a data export took too long")

    async def _store_part(self, zip_file: bytes) -> None:
        storage_path = build_personal_file_path(
            StorageBucket.EXPORTS, user_id=self.user_id, letter_id=None
        )
        # The row first, in a transaction of its own. When the worker dies in
        # the next line, the row still tells where the file is.
        async with open_own_transaction(
            self.tools.session_factory, lock_timeout=_LOCK_TIMEOUT
        ) as own_session:
            if not await repository.keep_running_export(
                own_session, self.data_export_id
            ):
                raise BackgroundWorkStoppedError(WorkStopReason.WORK_ENDED)
            await repository.add_file(
                own_session,
                self.data_export_id,
                part_number=len(self._own_storage_paths) + 1,
                storage_path=storage_path,
                size_bytes=len(zip_file),
            )
        self._own_storage_paths.append(storage_path)
        await store_encrypted_file_at_path(
            zip_file,
            StorageBucket.EXPORTS,
            storage_path,
            storage_adapter=self.tools.storage_adapter,
            encryption_keys=self.tools.encryption_keys,
        )

    async def _add_letter(
        self,
        archive: DataExportArchive,
        letter_number: int,
        letter: LetterForExport,
    ) -> None:
        # The connection is free again before the files are read.
        async with open_read_only_snapshot(self.tools.session_factory) as session:
            content = await letters_export_service.read_letter_for_export(
                session,
                user_id=self.user_id,
                letter_id=letter.letter_id,
                encryption_keys=self.tools.encryption_keys,
            )
            if content is None:
                # The user has deleted it since the list was read.
                return
            reply = await read_reply_for_export(
                session,
                user_id=self.user_id,
                letter_id=letter.letter_id,
                encryption_keys=self.tools.encryption_keys,
            )
        self.exported_letter_ids.append(letter.letter_id)

        day = get_berlin_calendar_day(letter.uploaded_at).isoformat()
        folder = f"letters/letter-{letter_number:03d}-{day}"
        await archive.add_file(f"{folder}/letter.json", build_json_file(content.values))
        await self._add_stored_files(archive, folder, content.files)
        if reply is not None:
            await archive.add_file(
                f"{folder}/reply.json", build_json_file(reply.values)
            )
            await self._add_stored_files(archive, folder, reply.files)

    async def _add_stored_files(
        self, archive: DataExportArchive, folder: str, files: Sequence[ExportedFile]
    ) -> None:
        for file in files:
            try:
                file_content = await read_encrypted_file(
                    file.bucket,
                    file.storage_path,
                    storage_adapter=self.tools.storage_adapter,
                    encryption_keys=self.tools.encryption_keys,
                )
            except StorageFileNotFoundError as error:
                # The letter was deleted, or its file was replaced just now.
                raise ExportedDataChangedError(
                    "A file went away during its export."
                ) from error
            await archive.add_file(f"{folder}/{file.file_name}", file_content)

    async def _add_account(self, archive: DataExportArchive) -> None:
        async with open_read_only_snapshot(self.tools.session_factory) as session:
            account = await users_repository.get_decrypted_user_by_id(
                session, self.user_id, self.tools.encryption_keys
            )
            transactions = await read_transactions_for_export(session, self.user_id)
            billing = await read_billing_for_export(session, self.user_id)
            push_devices = await read_push_devices_for_export(session, self.user_id)
            cases = await read_cases_for_export(
                session,
                user_id=self.user_id,
                encryption_keys=self.tools.encryption_keys,
            )
        if account is None:
            raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)
        await archive.add_file(
            "account.json",
            build_json_file(_build_account_values(account, push_devices)),
        )
        await archive.add_file("cases.json", build_json_file({"cases": cases}))
        await archive.add_file(
            "transactions.json", build_json_file({"transactions": transactions})
        )
        await archive.add_file("billing.json", build_json_file(billing))


def _build_account_values(
    account: DecryptedUser, push_devices: Sequence[dict[str, object]]
) -> dict[str, object]:
    # Named one by one: the identity hash, the ids of Stripe and of an earlier
    # account, and the role are internal.
    return {
        "customer_number": account.customer_number,
        "email": account.email,
        "first_name": account.first_name,
        "last_name": account.last_name,
        "date_of_birth": account.date_of_birth,
        "address": {
            "address_line": account.address_line,
            "postal_code": account.postal_code,
            "city": account.city,
        },
        "settings": {
            "reminder_email_enabled": account.reminder_email_enabled,
            "reminder_push_enabled": account.reminder_push_enabled,
            "reminder_days_before_deadline": list(
                account.reminder_days_before_deadline
            ),
            "push_devices": push_devices,
        },
        "account_status": account.account_status,
        "disclaimer_accepted_at": account.disclaimer_accepted_at,
        "privacy_terms_accepted_at": account.privacy_terms_accepted_at,
        "profile_completed_at": account.profile_completed_at,
        "last_login_at": account.last_login_at,
        "created_at": account.created_at,
    }
