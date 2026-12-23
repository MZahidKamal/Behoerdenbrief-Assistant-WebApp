"""The status of background work in the database, the same for every feature.

Background work belongs to one row, for example a letter that the AI reads. The
row has a status, and the frontend polls it (ARCHITECTURE §7.9). A feature
describes its table once with a `BackgroundWorkKind`. The functions here then
change the status in the same safe way for all features.

Each function gets the session of its caller and never commits (RULES §4.2).
The tasks that call them are built in `app/worker/background_tasks.py`.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core.database import open_database_connection
from app.core.exceptions import CommonErrorCode

# A service function gets the session of its step and the id of the row. Other
# arguments, such as an integration, are bound before, for example with `partial`.
WorkServiceFunction = Callable[[AsyncSession, UUID], Awaitable[None]]


class BackgroundWorkGoneError(Exception):
    """The row was deleted while its work was running.

    It rolls the work back. The task then ends without an error.
    """


@dataclass(frozen=True)
class BackgroundWorkKind:
    """One kind of background work: its table, its columns and its statuses.

    The default statuses are those of ARCHITECTURE §7.9. A table with other
    words names them, for example `pending` and `indexed`. When the table has no
    status for running work, `running_status` is the same as `waiting_status`.

    Attributes:
        name: A fixed, unique name, for example `letter_processing`.
        id_column: The primary key of the table.
        status_column: The column with the status of this work.
        error_code_column: The column for the error code, or `None` when the
            table has none.
        error_codes: The codes that this table may store (API_DESIGN §3.4).
        waiting_status: The work is sent and has not started.
        running_status: The work has started.
        done_status: The work has ended well.
        failed_status: The work has failed finally.
    """

    name: str
    id_column: InstrumentedAttribute[UUID]
    status_column: InstrumentedAttribute[str]
    error_code_column: InstrumentedAttribute[str | None] | None = None
    error_codes: frozenset[str] = frozenset()
    waiting_status: str = "queued"
    running_status: str = "processing"
    done_status: str = "ready"
    failed_status: str = "failed"

    @property
    def open_statuses(self) -> tuple[str, str]:
        """The statuses of work that has not ended yet."""
        return (self.waiting_status, self.running_status)

    def get_error_code(self, error: Exception) -> str:
        """Find the error code that the row stores after a final failure.

        Args:
            error: The error that ended the work.

        Returns:
            The `code` of the error when this table may store it, or else
            `internal_error`. Other codes are only for API answers.
        """
        error_code = getattr(error, "code", None)
        if error_code in self.error_codes:
            return str(error_code)
        return CommonErrorCode.INTERNAL_ERROR


async def do_background_work(
    session: AsyncSession,
    work_kind: BackgroundWorkKind,
    work_id: UUID,
    service_function: WorkServiceFunction,
) -> None:
    """Do the work and set the final status in the same transaction.

    Args:
        session: The session of this step.
        work_kind: The kind of the work.
        work_id: The id of the row.
        service_function: Does the work. It can also set another final status
            itself, for example `failed` together with other rows.

    Raises:
        DatabaseUnavailableError: The database cannot be reached.
        BackgroundWorkGoneError: The row was deleted while the work ran.
        Exception: Any error of the service function, unchanged.
    """
    await open_database_connection(session)
    await service_function(session, work_id)

    # A status that the service has set itself stays. No row at all means that
    # the user deleted the item, so the results are thrown away.
    is_done = await _end_open_work(session, work_kind, work_id, work_kind.done_status)
    if not is_done and await _get_status(session, work_kind, work_id) is None:
        raise BackgroundWorkGoneError("The row of the work was deleted.")


async def mark_background_work_failed(
    session: AsyncSession,
    work_kind: BackgroundWorkKind,
    work_id: UUID,
    error_code: str,
) -> bool:
    """Set the row to failed after the last try, when its work is still open.

    Finished work is never overwritten: an error can also come after the
    commit of the work.

    Args:
        session: The session of this step.
        work_kind: The kind of the work.
        work_id: The id of the row.
        error_code: The code from `get_error_code`, never an error text.

    Returns:
        False when the row is gone, or else True.

    Raises:
        DatabaseUnavailableError: The database cannot be reached.
    """
    await open_database_connection(session)
    if await _end_open_work(
        session, work_kind, work_id, work_kind.failed_status, error_code
    ):
        return True
    return await _get_status(session, work_kind, work_id) is not None


async def _end_open_work(
    session: AsyncSession,
    work_kind: BackgroundWorkKind,
    work_id: UUID,
    final_status: str,
    error_code: str | None = None,
) -> bool:
    # One statement checks the status and changes it, so nothing can happen in
    # between. The result says whether the row was still open.
    statement = (
        update(work_kind.id_column.class_)
        .where(
            work_kind.id_column == work_id,
            work_kind.status_column.in_(work_kind.open_statuses),
        )
        .values({work_kind.status_column: final_status})
        .returning(work_kind.id_column)
        .execution_options(synchronize_session=False)
    )
    # Good work also removes the code of an earlier failure.
    if work_kind.error_code_column is not None:
        statement = statement.values({work_kind.error_code_column: error_code})
    result = await session.execute(statement)
    return result.scalar_one_or_none() is not None


async def _get_status(
    session: AsyncSession, work_kind: BackgroundWorkKind, work_id: UUID
) -> str | None:
    # `None` means that the row is gone: every table has a status in each row.
    result = await session.execute(
        select(work_kind.status_column).where(work_kind.id_column == work_id)
    )
    return result.scalar_one_or_none()
