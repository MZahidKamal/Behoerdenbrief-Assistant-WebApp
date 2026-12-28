"""The period of a list: the query parameters `from` and `to` (API_DESIGN §1.4).

Both are calendar days in Europe/Berlin, both are included and both can be
missing. Several lists share this rule, so its borders are in one place.

Use it in a route like this:

    period: Annotated[UtcPeriod, Depends(get_list_period)]
"""

from datetime import date, datetime
from typing import Annotated, Final

from fastapi import Query
from fastapi.exceptions import RequestValidationError
from pydantic import AfterValidator, BeforeValidator
from pydantic_core import PydanticCustomError
from sqlalchemy import ColumnElement
from sqlalchemy.orm import InstrumentedAttribute

from app.core.date_and_time import UtcPeriod, get_utc_period_of_berlin_days
from app.core.exceptions import FieldErrorCode
from app.core.schema_validators import require_iso_date_text

# The app has no older data. Without a limit, a day near the year 1 or 9999
# could not be converted and would give a 500 answer.
EARLIEST_PERIOD_DAY: Final = date(2000, 1, 1)
LATEST_PERIOD_DAY: Final = date(2100, 12, 31)


def _require_possible_day(day: date) -> date:
    if not EARLIEST_PERIOD_DAY <= day <= LATEST_PERIOD_DAY:
        raise PydanticCustomError(
            FieldErrorCode.OUT_OF_RANGE,
            "The day must be between 2000-01-01 and 2100-12-31.",
        )
    return day


PeriodDay = Annotated[
    date, BeforeValidator(require_iso_date_text), AfterValidator(_require_possible_day)
]


def get_list_period(
    first_day: Annotated[PeriodDay | None, Query(alias="from")] = None,
    last_day: Annotated[PeriodDay | None, Query(alias="to")] = None,
) -> UtcPeriod:
    """Read `from` and `to` from the query (a FastAPI dependency).

    A wrong day gives `422 validation_failed` with the pointer `/query/from` or
    `/query/to`.

    Args:
        first_day: The first Berlin day, or `None` for no border.
        last_day: The last Berlin day, or `None` for no border.

    Returns:
        The period in UTC.

    Raises:
        RequestValidationError: `to` is before `from` (`out_of_range` at
            `/query/to`).
    """
    if first_day is not None and last_day is not None and last_day < first_day:
        raise RequestValidationError(
            [
                {
                    "type": FieldErrorCode.OUT_OF_RANGE,
                    "loc": ("query", "to"),
                    "msg": "The last day must not be before the first day.",
                }
            ]
        )
    return get_utc_period_of_berlin_days(first_day, last_day)


def build_period_conditions(
    time_column: InstrumentedAttribute[datetime]
    | InstrumentedAttribute[datetime | None],
    period: UtcPeriod,
) -> list[ColumnElement[bool]]:
    """Build the conditions that keep only the rows of a period.

    A row without a time fits no border, so it is only in a list without a
    period.

    Args:
        time_column: The column that the period counts.
        period: The period in UTC.

    Returns:
        No, one or two conditions for a `where`.
    """
    conditions: list[ColumnElement[bool]] = []
    if period.start is not None:
        conditions.append(time_column >= period.start)
    if period.end is not None:
        conditions.append(time_column < period.end)
    return conditions
