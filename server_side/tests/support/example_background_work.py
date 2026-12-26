"""An example of background work: a table, its kind of work and its task.

No feature has background work yet, so the example lives only in the tests. It
is built like a real feature: a model, a `BackgroundWorkKind`, a service
function and a thin task. The table is not part of the app's `Base`, so
Alembic never sees it; a fixture creates it in the TestDB and drops it again.
"""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from celery import Celery, Task
from pydantic import SecretStr
from sqlalchemy import (
    DateTime,
    Interval,
    MetaData,
    delete,
    func,
    insert,
    select,
    text,
    type_coerce,
)
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.background_work import (
    BackgroundWorkKind,
    WorkFailureFunction,
    WorkServiceFunction,
    create_work_start_count_column,
)
from app.worker.background_tasks import (
    DEFAULT_RETRY_DELAYS_SECONDS,
    create_background_task,
)
from tests.support.worker_runtime import use_own_connection

EXAMPLE_TASK_NAME = "tests.do_example_work"

# Long enough for every test that must not reach its limit.
EXAMPLE_TIMEOUT_SECONDS = 30


class ExampleWorkErrorCode(StrEnum):
    """The error codes that the example table may store."""

    LLM_UNAVAILABLE = "llm_unavailable"
    INTERNAL_ERROR = "internal_error"


class ExampleBase(DeclarativeBase):
    """An own parent class, so the app's metadata never has the table."""

    metadata = MetaData()


class ExampleWork(ExampleBase):
    """One piece of example work, like a letter that the AI reads."""

    __tablename__ = "example_background_works"

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    work_status: Mapped[str]
    error_code: Mapped[str | None]
    result_text: Mapped[str | None]
    work_start_count: Mapped[int] = create_work_start_count_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


EXAMPLE_WORK_KIND = BackgroundWorkKind(
    name="example_work",
    id_column=ExampleWork.id,
    status_column=ExampleWork.work_status,
    start_count_column=ExampleWork.work_start_count,
    updated_at_column=ExampleWork.updated_at,
    error_code_column=ExampleWork.error_code,
    error_codes=frozenset(ExampleWorkErrorCode),
)


@dataclass(frozen=True)
class ExampleWorkRow:
    """The committed values of one row, read from another connection.

    Most tests start the work once, so this is the normal start count.
    """

    work_status: str
    error_code: str | None
    result_text: str | None
    work_start_count: int = 1


async def create_example_work_table(connection: AsyncConnection) -> None:
    """Create the empty table, also when a broken test run left an old one.

    Like every real table, it has the trigger that sets `updated_at` on each
    update (DATA_MODEL §1). An insert can still set an old time.

    Args:
        connection: A connection to the TestDB.
    """
    await connection.run_sync(ExampleBase.metadata.drop_all)
    await connection.run_sync(ExampleBase.metadata.create_all)
    await connection.execute(
        text(
            "CREATE TRIGGER set_updated_at_on_example_background_works "
            "BEFORE UPDATE ON example_background_works "
            "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
        )
    )


async def drop_example_work_table(connection: AsyncConnection) -> None:
    """Drop the table, so the TestDB is as the migrations left it.

    Args:
        connection: A connection to the TestDB.
    """
    await connection.run_sync(ExampleBase.metadata.drop_all)


def add_example_work(test_database_url: SecretStr, **column_values: object) -> UUID:
    """Save one row, as a service does before it sends the task.

    Args:
        test_database_url: The checked TestDB URL.
        **column_values: Values that differ from new, queued work.

    Returns:
        The id of the row.
    """
    row_values = {"work_status": "queued", **column_values}

    async def insert_row(connection: AsyncConnection) -> UUID:
        result = await connection.execute(
            insert(ExampleWork).values(row_values).returning(ExampleWork.id)
        )
        return result.scalar_one()

    return asyncio.run(use_own_connection(test_database_url, insert_row))


def add_old_example_works(
    test_database_url: SecretStr, *ages_minutes: int, **column_values: object
) -> list[UUID]:
    """Save one row per age, as if nobody had changed it for that time.

    The age is counted from the time of the database, so a difference between
    the clocks of the computer and of Postgres does not matter.

    Args:
        test_database_url: The checked TestDB URL.
        *ages_minutes: The minutes since the last change of each row.
        **column_values: Values that differ from new, queued work.

    Returns:
        The ids of the rows, in the order of the ages.
    """

    async def insert_rows(connection: AsyncConnection) -> list[UUID]:
        work_ids = []
        for age_minutes in ages_minutes:
            row_values = {
                "work_status": "queued",
                "updated_at": func.now() - timedelta(minutes=age_minutes),
                **column_values,
            }
            result = await connection.execute(
                insert(ExampleWork).values(row_values).returning(ExampleWork.id)
            )
            work_ids.append(result.scalar_one())
        return work_ids

    return asyncio.run(use_own_connection(test_database_url, insert_rows))


async def read_example_work_age(
    test_database_url: SecretStr, work_id: UUID
) -> timedelta:
    """Read from another connection how long ago the row was changed.

    Args:
        test_database_url: The checked TestDB URL.
        work_id: The id of the row.

    Returns:
        The committed age, counted from the time of the database.
    """

    async def read_age(connection: AsyncConnection) -> timedelta:
        age = type_coerce(func.now() - ExampleWork.updated_at, Interval)
        result = await connection.execute(select(age).where(ExampleWork.id == work_id))
        return result.scalar_one()

    return await use_own_connection(test_database_url, read_age)


async def read_example_work(
    test_database_url: SecretStr, work_id: UUID
) -> ExampleWorkRow | None:
    """Read the committed values of one row from another connection.

    Args:
        test_database_url: The checked TestDB URL.
        work_id: The id of the row.

    Returns:
        The values, or `None` when the row is gone.
    """

    async def read_row(connection: AsyncConnection) -> ExampleWorkRow | None:
        result = await connection.execute(
            select(
                ExampleWork.work_status,
                ExampleWork.error_code,
                ExampleWork.result_text,
                ExampleWork.work_start_count,
            ).where(ExampleWork.id == work_id)
        )
        row = result.one_or_none()
        return None if row is None else ExampleWorkRow(*row)

    return await use_own_connection(test_database_url, read_row)


async def delete_example_work(test_database_url: SecretStr, work_id: UUID) -> None:
    """Delete one row from another connection, like a user who deletes a letter.

    Args:
        test_database_url: The checked TestDB URL.
        work_id: The id of the row.
    """

    async def delete_row(connection: AsyncConnection) -> None:
        await connection.execute(delete(ExampleWork).where(ExampleWork.id == work_id))

    await use_own_connection(test_database_url, delete_row)


@contextmanager
def register_example_task(
    celery_app: Celery,
    service_function: WorkServiceFunction,
    *,
    timeout_seconds: int = EXAMPLE_TIMEOUT_SECONDS,
    retry_delays_seconds: tuple[float, ...] = DEFAULT_RETRY_DELAYS_SECONDS,
    work_kind: BackgroundWorkKind = EXAMPLE_WORK_KIND,
    task_name: str = EXAMPLE_TASK_NAME,
    failure_function: WorkFailureFunction | None = None,
) -> Iterator[Task[[str], None]]:
    """Add the example task to the app, and remove it at the end.

    The call inside is all that a feature writes in its `tasks.py`.

    Args:
        celery_app: The app that gets the task.
        service_function: Does the work of this test.
        timeout_seconds: The time limit of the work.
        retry_delays_seconds: The delays before the retries.
        work_kind: Describes the table and its statuses.
        task_name: Another name, for a test with two tasks.
        failure_function: Saves more after the final failure.

    Yields:
        The task.
    """
    do_example_work = create_background_task(
        celery_app,
        name=task_name,
        work_kind=work_kind,
        service_function=service_function,
        failure_function=failure_function,
        timeout_seconds=timeout_seconds,
        retry_delays_seconds=retry_delays_seconds,
    )
    try:
        yield do_example_work
    finally:
        celery_app.tasks.unregister(task_name)
