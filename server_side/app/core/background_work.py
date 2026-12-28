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
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from sqlalchemy import Interval, func, select, text, type_coerce, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, MappedColumn, mapped_column

from app.core.database import open_database_connection
from app.core.exceptions import CommonErrorCode

# A service function gets the session of its step and the id of the row. Other
# arguments, such as an integration, are bound before, for example with `partial`.
WorkServiceFunction = Callable[[AsyncSession, UUID], Awaitable[None]]

# After the final failure, a feature can save more than the error code, for
# example the tokens that the failed run has paid for. It gets the session of
# the failure step, the id of the row and the last error.
WorkFailureFunction = Callable[[AsyncSession, UUID, Exception], Awaitable[None]]


# A start is counted before the work, so a crash counts too. Without this limit,
# work that kills its worker would come back for ever. The first run and three
# retries need four starts, so two starts are left for crashes.
MAXIMUM_WORK_STARTS = 6

# Open work is stuck when nobody changed its row for this time and nobody holds
# its lock. The lock protects work that runs, so this time can be shorter than
# the longest task.
STUCK_WORK_AGE = timedelta(minutes=15)

# After a long outage, many rows can be stuck. The next run takes the rest.
MAXIMUM_RESTARTS_PER_RUN = 100


class WorkStopReason(StrEnum):
    """Why a run ends without doing or saving its work."""

    # The user deleted the item.
    ROW_DELETED = "row_deleted"
    # The work is already done or failed.
    WORK_ENDED = "work_ended"
    # Another run is working on the same row at this moment.
    OTHER_RUN = "other_run"
    # The content of the row changed while the work ran, so its result is old.
    CONTENT_CHANGED = "content_changed"
    # The service has saved and committed its result itself, in a session of
    # its own. The session of the work is not needed any more.
    RESULT_SAVED = "result_saved"


class BackgroundWorkStoppedError(Exception):
    """This run has nothing more to do or to save, and that is no problem.

    It rolls the step back. The task then ends without an error.

    Args:
        reason: Why the run stops.
    """

    def __init__(self, reason: WorkStopReason) -> None:
        self.reason = reason
        super().__init__(f"The background work stops: {reason}.")


def create_work_start_count_column() -> MappedColumn[int]:
    """Create the column that counts the starts of background work.

    Every table with background work has it (DATA_MODEL §11):
    `work_start_count: Mapped[int] = create_work_start_count_column()`. A
    service that sends the work again for the user sets it to 0 together with
    the waiting status.

    Returns:
        A new column. It is never empty and starts at 0.
    """
    return mapped_column(nullable=False, server_default=text("0"))


@dataclass(frozen=True)
class BackgroundWorkKind:
    """One kind of background work: its table, its columns and its statuses.

    The default statuses are those of ARCHITECTURE §7.9. A table with other
    words names them, for example `pending` and `indexed`. When the table has no
    status for running work, `running_status` is the same as `waiting_status`.

    Attributes:
        name: A fixed, unique name, for example `letter_processing`. It is part
            of the lock, so two kinds of work on one row do not stop each other.
        id_column: The primary key of the table.
        status_column: The column with the status of this work.
        start_count_column: The column from `create_work_start_count_column`.
        updated_at_column: The time of the last change of the row, set by the
            trigger of the table. It shows how long the work did not move.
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
    start_count_column: InstrumentedAttribute[int]
    updated_at_column: InstrumentedAttribute[datetime]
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


@dataclass(frozen=True)
class StuckWork:
    """One row whose task must be sent again, as it was before.

    Attributes:
        work_id: The id of the row.
        status: The status, waiting or running. The restart does not change it.
        start_count: How often the work was started until now.
        age: How long the row was not changed.
    """

    work_id: UUID
    status: str
    start_count: int
    age: timedelta


async def claim_background_work(
    session: AsyncSession, work_kind: BackgroundWorkKind, work_id: UUID
) -> bool:
    """Start the work: set the row to running and count the start.

    The caller commits it before the work begins. So the frontend sees the
    status, and a crash of the work is counted.

    A row that is already running, but whose lock is free, was left by a worker
    that died. It starts again.

    Args:
        session: The session of this step.
        work_kind: The kind of the work.
        work_id: The id of the row.

    Returns:
        True when the work may begin. False when it was started too often: the
        row is then failed with `internal_error`.

    Raises:
        DatabaseUnavailableError: The database cannot be reached.
        BackgroundWorkStoppedError: There is nothing to do for this run.
    """
    # The lock comes first. A status that was read before it could be old: the
    # other run may end its work between the two statements.
    await open_database_connection(session)
    if not await _lock_background_work(session, work_kind, work_id):
        raise BackgroundWorkStoppedError(WorkStopReason.OTHER_RUN)

    # `FOR UPDATE`: the user cannot delete or restart the item in between.
    result = await session.execute(
        select(work_kind.status_column, work_kind.start_count_column)
        .where(work_kind.id_column == work_id)
        .with_for_update()
    )
    row = result.one_or_none()
    if row is None:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)
    status, start_count = row
    if status not in work_kind.open_statuses:
        raise BackgroundWorkStoppedError(WorkStopReason.WORK_ENDED)

    if start_count >= MAXIMUM_WORK_STARTS:
        await _end_open_work(
            session,
            work_kind,
            work_id,
            work_kind.failed_status,
            CommonErrorCode.INTERNAL_ERROR,
        )
        return False

    await session.execute(
        update(work_kind.id_column.class_)
        .where(work_kind.id_column == work_id)
        .values(
            {
                work_kind.status_column: work_kind.running_status,
                work_kind.start_count_column: start_count + 1,
            }
        )
        .execution_options(synchronize_session=False)
    )
    return True


async def do_background_work(
    session: AsyncSession,
    work_kind: BackgroundWorkKind,
    work_id: UUID,
    service_function: WorkServiceFunction,
) -> None:
    """Do the claimed work and set the final status in the same transaction.

    The lock is held until the commit. When the worker dies, its connection
    ends and Postgres frees the lock.

    Args:
        session: The session of this step.
        work_kind: The kind of the work.
        work_id: The id of the row.
        service_function: Does the work. It can also set another final status
            itself, for example `failed` together with other rows.

    Raises:
        DatabaseUnavailableError: The database cannot be reached.
        BackgroundWorkStoppedError: Another run works on the row, the row is no
            longer running, or it was deleted, also while the work ran.
        Exception: Any error of the service function, unchanged.
    """
    # Between the claim and this step, another run can have been faster.
    await open_database_connection(session)
    if not await _lock_background_work(session, work_kind, work_id):
        raise BackgroundWorkStoppedError(WorkStopReason.OTHER_RUN)
    status = await _get_status(session, work_kind, work_id)
    if status is None:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)
    if status != work_kind.running_status:
        raise BackgroundWorkStoppedError(WorkStopReason.WORK_ENDED)

    await service_function(session, work_id)

    # A status that the service has set itself stays. No row at all means that
    # the user deleted the item, so the results are thrown away.
    is_done = await _end_open_work(session, work_kind, work_id, work_kind.done_status)
    if not is_done and await _get_status(session, work_kind, work_id) is None:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)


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
    # Without the lock, another run has started the same work after this one
    # failed. The row belongs to that run now.
    await open_database_connection(session)
    if await _lock_background_work(session, work_kind, work_id):
        await _end_open_work(
            session, work_kind, work_id, work_kind.failed_status, error_code
        )
    return await _get_status(session, work_kind, work_id) is not None


async def prepare_stuck_work_restarts(
    session: AsyncSession, work_kind: BackgroundWorkKind
) -> list[StuckWork]:
    """Choose the stuck rows of one kind and start their waiting time again.

    The caller commits and then sends the task of each row. Only `updated_at`
    changes here: the next start of the task sets the status, counts the start
    and ends work that was started too often.

    Args:
        session: The session of this step.
        work_kind: The kind of the work.

    Returns:
        The stuck rows, the oldest first, at most `MAXIMUM_RESTARTS_PER_RUN`.

    Raises:
        DatabaseUnavailableError: The database cannot be reached.
    """
    # The trigger writes `updated_at` with the time of the database, so the age
    # is counted with the same clock. `skip_locked`: a row that another
    # transaction holds is in use, and the job never waits for it.
    await open_database_connection(session)
    age = type_coerce(func.now() - work_kind.updated_at_column, Interval)
    result = await session.execute(
        select(
            work_kind.id_column,
            work_kind.status_column,
            work_kind.start_count_column,
            age,
        )
        .where(
            work_kind.status_column.in_(work_kind.open_statuses),
            age > STUCK_WORK_AGE,
        )
        .order_by(work_kind.updated_at_column)
        .limit(MAXIMUM_RESTARTS_PER_RUN)
        .with_for_update(skip_locked=True)
    )
    old_works = [StuckWork(*row) for row in result]

    # Each lock is tried only now. Inside the query, Postgres could also lock
    # rows that the limit then leaves out.
    stuck_works = [
        old_work
        for old_work in old_works
        if await _lock_background_work(session, work_kind, old_work.work_id)
    ]
    if stuck_works:
        await session.execute(
            update(work_kind.id_column.class_)
            .where(work_kind.id_column.in_([work.work_id for work in stuck_works]))
            .values({work_kind.updated_at_column: func.now()})
            .execution_options(synchronize_session=False)
        )
    return stuck_works


async def _lock_background_work(
    session: AsyncSession, work_kind: BackgroundWorkKind, work_id: UUID
) -> bool:
    # An advisory lock is a lock on a number that we choose, not on a row, so
    # the user can still delete the item. Postgres makes the number from the
    # text and frees the lock at the end of the transaction. This call never
    # waits: False means that another run has the lock.
    lock_text = f"{work_kind.name}:{work_id}"
    result = await session.execute(
        select(func.pg_try_advisory_xact_lock(func.hashtextextended(lock_text, 0)))
    )
    return bool(result.scalar_one())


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
