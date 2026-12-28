"""Unit tests: only the save of a paid result is tried again (`repeated_save.py`).

The clock is virtual and the database is not used. The tests with a real one are in
`tests/tasks/test_answer_chat_message.py`.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import cast

import allure
import asyncpg  # type: ignore[import-untyped]  # the package has no types
import pytest
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import repeated_save
from app.core.background_work import BackgroundWorkStoppedError, WorkStopReason
from app.core.exceptions import TemporaryError
from app.core.repeated_save import (
    MAX_SAVE_SECONDS,
    SaveFailedError,
    save_in_own_transaction,
)
from app.features.replies.tasks import CHAT_ANSWER_RESERVE_SECONDS
from tests.support.virtual_time import get_virtual_time_loop, run_in_virtual_time

pytestmark = [allure.feature("server")]

SAVE_STORY = "MEMORY D-346 (save)"
SECRET_TEXT = "Geheimer Brief"  # noqa: S105  # An invented text, no password.


class _DriverError(Exception):
    """An error of the driver with the code of Postgres."""

    def __init__(self, sqlstate: str | None) -> None:
        super().__init__(SECRET_TEXT)
        self.sqlstate = sqlstate


def _build_database_error(
    sqlstate: str | None, *, is_connection_lost: bool = False
) -> DBAPIError:
    return DBAPIError(
        "UPDATE",
        None,
        _DriverError(sqlstate),
        connection_invalidated=is_connection_lost,
    )


class _SaveTries:
    """Ends each try as prepared: an error, a try that hangs, or a good one."""

    def __init__(self, *endings: Exception | str) -> None:
        self.endings = list(endings)
        self.start_times: list[float] = []

    async def save(self, _session: AsyncSession) -> str:
        """Do one try."""
        self.start_times.append(get_virtual_time_loop().time())
        ending = self.endings.pop(0)
        if isinstance(ending, Exception):
            raise ending
        if ending == "hang":
            await asyncio.Event().wait()
        return ending


@pytest.fixture
def _no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    @asynccontextmanager
    async def open_nothing(
        _session_factory: object, *, lock_timeout: timedelta
    ) -> AsyncIterator[None]:
        assert lock_timeout == timedelta(seconds=2)
        yield None

    monkeypatch.setattr(repeated_save, "open_own_transaction", open_nothing)


def _save(tries: _SaveTries) -> str:
    session_factory = cast(async_sessionmaker[AsyncSession], None)
    return run_in_virtual_time(save_in_own_transaction(session_factory, tries.save))


@pytest.mark.usefixtures("_no_database")
@pytest.mark.parametrize(
    "error",
    [
        pytest.param(ConnectionRefusedError(), id="closed-port"),
        pytest.param(TimeoutError(), id="time-limit"),
        pytest.param(PoolTimeoutError(), id="no-free-connection"),
        pytest.param(
            _build_database_error(None, is_connection_lost=True), id="lost-connection"
        ),
        *(
            pytest.param(_build_database_error(sqlstate), id=sqlstate)
            for sqlstate in ("08006", "40001", "40P01", "53300", "55P03", "57P01")
        ),
        # While a connection opens, the driver's own error arrives.
        pytest.param(asyncpg.CannotConnectNowError("starting"), id="driver-57P03"),
    ],
)
def test_temporary_problem_is_tried_again(error: Exception) -> None:
    allure.dynamic.story(SAVE_STORY)
    tries = _SaveTries(error, "saved")

    assert _save(tries) == "saved"
    assert len(tries.start_times) == 2


@pytest.mark.usefixtures("_no_database")
@pytest.mark.parametrize(
    "error",
    [
        pytest.param(ValueError(), id="mistake-in-our-code"),
        pytest.param(_build_database_error("23514"), id="broken-check"),
        pytest.param(_build_database_error("57014"), id="cancelled-statement"),
        pytest.param(_build_database_error(None), id="unknown-database-error"),
        pytest.param(asyncpg.InvalidPasswordError("wrong"), id="wrong-password"),
        pytest.param(
            BackgroundWorkStoppedError(WorkStopReason.WORK_ENDED), id="work-ended"
        ),
    ],
)
def test_other_error_goes_through_at_once(error: Exception) -> None:
    allure.dynamic.story(SAVE_STORY)
    tries = _SaveTries(error, "saved")

    with pytest.raises(type(error)) as raised:
        _save(tries)

    assert raised.value is error
    assert len(tries.start_times) == 1


@pytest.mark.usefixtures("_no_database")
def test_save_ends_inside_the_reserve_when_every_try_hangs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(SAVE_STORY)
    tries = _SaveTries("hang", "hang", "hang", "hang", "saved")

    async def save_and_read_time() -> float:
        session_factory = cast(async_sessionmaker[AsyncSession], None)
        with pytest.raises(SaveFailedError) as raised:
            await save_in_own_transaction(session_factory, tries.save)
        # A temporary error would start the paid work again.
        assert not isinstance(raised.value, TemporaryError)
        assert (raised.value.__cause__, raised.value.__context__) == (None, None)
        return get_virtual_time_loop().time()

    with caplog.at_level(logging.INFO, logger="app"):
        end_time = run_in_virtual_time(save_and_read_time())

    # Seven seconds for each try, with pauses of one, three and eight seconds. The
    # limit also counts two seconds for each connection that must be closed.
    first_time = tries.start_times[0]
    assert [time - first_time for time in tries.start_times] == [0, 8, 18, 33]
    assert end_time - first_time == 40
    assert MAX_SAVE_SECONDS == 40 + 4 * 2
    # Ten seconds and more stay for reading before the loop and for the end.
    assert MAX_SAVE_SECONDS + 10 <= CHAT_ANSWER_RESERVE_SECONDS

    # One line for each try, and only the last one says that nothing follows.
    assert [vars(record).get("is_last_try") for record in caplog.records] == [
        False,
        False,
        False,
        True,
    ]


@pytest.mark.usefixtures("_no_database")
def test_log_line_of_a_failed_try_shows_only_the_error_type(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("SECURITY §15")

    with caplog.at_level(logging.DEBUG, logger="app"):
        _save(_SaveTries(_build_database_error("55P03"), "saved"))

    [record] = caplog.records
    assert (record.levelname, vars(record).get("error_type")) == (
        "WARNING",
        "DBAPIError",
    )
    assert SECRET_TEXT not in str(vars(record))
