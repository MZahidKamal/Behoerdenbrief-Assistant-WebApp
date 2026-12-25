"""Seed data: insert the initial rows of `seed/initial_data.toml` (DATA_MODEL §12).

The seed inserts only rows that do not exist yet and never updates or deletes
a row, so changes made by admin are kept (MEMORY D-031). It writes no admin
audit entry: `admin_audit_logs.admin_user_id` needs an admin, and the seed
runs without one (DATA_MODEL §3.10).

An authority is found by its name. A plan is found only by its type: an admin
can rename a plan, and then the next deployment would add the old one again.
"""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities import repository as authorities_repository
from app.features.authorities.schemas import AuthorityCreateRequest
from app.features.billing import repository as billing_repository
from app.features.billing.constants import (
    PLAN_DISPLAY_NAME_MAX_CHARACTERS,
    TRIAL_DURATION_MAX_DAYS,
    Currency,
    LimitScope,
    PlanType,
)

# The biggest number of a Postgres `integer` column. A bigger one in the file
# must be refused here, not by an error of the database.
POSTGRES_INTEGER_MAX = 2_147_483_647

# Postgres makes the number of the lock from this text. Only one seed can hold
# the lock at a time.
SEED_LOCK_TEXT = "seed_initial_data"


class InitialAuthority(AuthorityCreateRequest):
    """One launch authority of the seed file, with the rules of the admin API.

    An unknown key is refused, so a typo such as `alternative_name` cannot drop
    the other names without a message.
    """

    model_config = ConfigDict(extra="forbid")


class InitialPlan(BaseModel):
    """What both plans of the seed file have, with the limits of the table.

    `strict`: a number must be a number and a truth value must be a truth
    value. So `"5"` or `true` never becomes a limit.

    Attributes:
        display_name: The name that the user sees.
        transaction_limit: The transactions per calendar month.
        limit_scope: Whether the limit counts per authority or in total.
        chat_message_limit_per_letter: The messages a user can write per letter.
        is_active: Whether the plan is offered.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    display_name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=PLAN_DISPLAY_NAME_MAX_CHARACTERS,
        ),
    ]
    transaction_limit: Annotated[int, Field(ge=1, le=POSTGRES_INTEGER_MAX)]
    # Not strict: the file can only hold the text of an enum value.
    limit_scope: Annotated[LimitScope, Field(strict=False)]
    chat_message_limit_per_letter: Annotated[int, Field(ge=0, le=POSTGRES_INTEGER_MAX)]
    is_active: bool


class InitialTrialPlan(InitialPlan):
    """The free trial of the seed file. A price is an unknown key here.

    Attributes:
        trial_duration_days: How long the trial runs.
    """

    trial_duration_days: Annotated[int, Field(ge=1, le=TRIAL_DURATION_MAX_DAYS)]


class InitialPaidPlan(InitialPlan):
    """The paid plan of the seed file. It never comes without its price.

    Attributes:
        price_amount_cents: The price per month in cents.
        currency: The currency of the price.
    """

    price_amount_cents: Annotated[int, Field(ge=1, le=POSTGRES_INTEGER_MAX)]
    currency: Annotated[Currency, Field(strict=False)]


class InitialData(BaseModel):
    """The content of the seed file.

    Attributes:
        authorities: The launch authorities (RAG §3.1).
        trial_plan: The free trial.
        paid_plan: The paid plan with its first price.
    """

    model_config = ConfigDict(extra="forbid")

    authorities: list[InitialAuthority]
    trial_plan: InitialTrialPlan
    paid_plan: InitialPaidPlan


@dataclass(frozen=True)
class SeedResult:
    """What the seed did with the rows of one kind.

    Attributes:
        inserted_names: The names of the inserted rows, in file order.
        skipped_names: The names of the rows that existed already. They are
            left as they are.
    """

    inserted_names: tuple[str, ...]
    skipped_names: tuple[str, ...]


def load_initial_data(seed_file_path: Path) -> InitialData:
    """Read and check the seed file.

    Args:
        seed_file_path: The TOML file with the seed data.

    Returns:
        The checked seed data.

    Raises:
        OSError: The file cannot be read.
        tomllib.TOMLDecodeError: The file is not valid TOML.
        pydantic.ValidationError: A value breaks a rule, or a key is unknown.
    """
    with seed_file_path.open("rb") as seed_file:
        seed_content = tomllib.load(seed_file)
    return InitialData.model_validate(seed_content)


async def insert_missing_authorities(
    database_session: AsyncSession, authorities: Sequence[InitialAuthority]
) -> SeedResult:
    """Insert each authority whose name does not exist yet, case ignored.

    An existing row is never changed. The caller commits.

    Args:
        database_session: The session to insert with.
        authorities: The authorities of the seed file.

    Returns:
        The inserted and the skipped names.
    """
    inserted_names: list[str] = []
    skipped_names: list[str] = []
    for authority in authorities:
        # The repository inserts in a savepoint and returns `None` when the
        # name exists already; the savepoint keeps the session usable.
        created_authority = await authorities_repository.create_authority(
            database_session,
            display_name=authority.display_name,
            description=authority.description,
            alternative_names=authority.alternative_names,
            is_active=authority.is_active,
        )
        if created_authority is None:
            skipped_names.append(authority.display_name)
        else:
            inserted_names.append(authority.display_name)
    return SeedResult(
        inserted_names=tuple(inserted_names), skipped_names=tuple(skipped_names)
    )


async def insert_missing_plans(
    database_session: AsyncSession,
    trial_plan: InitialTrialPlan,
    paid_plan: InitialPaidPlan,
) -> SeedResult:
    """Insert each plan whose type has no plan at all, active or not.

    The name is never compared, because an admin can rename a plan. An existing
    row is never changed. The caller holds the lock of the seed and commits.

    Args:
        database_session: The session to insert with.
        trial_plan: The free trial of the seed file.
        paid_plan: The paid plan of the seed file, with its price.

    Returns:
        The inserted names, and the names that the existing plans have now.
    """
    inserted_names: list[str] = []

    # An admin can switch the free trial off. It must not come back then.
    trial_names = await billing_repository.list_plan_names_by_type(
        database_session, PlanType.TRIAL
    )
    if not trial_names:
        await billing_repository.create_plan(
            database_session,
            display_name=trial_plan.display_name,
            plan_type=PlanType.TRIAL,
            trial_duration_days=trial_plan.trial_duration_days,
            transaction_limit=trial_plan.transaction_limit,
            limit_scope=trial_plan.limit_scope,
            chat_message_limit_per_letter=trial_plan.chat_message_limit_per_letter,
            is_active=trial_plan.is_active,
        )
        inserted_names.append(trial_plan.display_name)

    # The paid plan and its price belong together.
    paid_names = await billing_repository.list_plan_names_by_type(
        database_session, PlanType.PAID
    )
    if not paid_names:
        created_plan = await billing_repository.create_plan(
            database_session,
            display_name=paid_plan.display_name,
            plan_type=PlanType.PAID,
            trial_duration_days=None,
            transaction_limit=paid_plan.transaction_limit,
            limit_scope=paid_plan.limit_scope,
            chat_message_limit_per_letter=paid_plan.chat_message_limit_per_letter,
            is_active=paid_plan.is_active,
        )
        await billing_repository.create_current_plan_price(
            database_session,
            plan=created_plan,
            price_amount_cents=paid_plan.price_amount_cents,
            currency=paid_plan.currency,
        )
        inserted_names.append(paid_plan.display_name)

    return SeedResult(
        inserted_names=tuple(inserted_names),
        skipped_names=(*trial_names, *paid_names),
    )


async def seed_initial_data_into_database(
    database_session: AsyncSession, initial_data: InitialData
) -> int:
    """Insert the missing seed rows in one transaction and print what happened.

    Args:
        database_session: The session to insert with.
        initial_data: The checked seed data.

    Returns:
        0, the exit code for success.
    """
    # A second seed waits here until the first one has ended. Then it sees the
    # rows of the first one. No unique rule could stop a second paid plan.
    # Postgres frees the lock at the end of the transaction.
    await database_session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(SEED_LOCK_TEXT, 0)))
    )
    authority_result = await insert_missing_authorities(
        database_session, initial_data.authorities
    )
    plan_result = await insert_missing_plans(
        database_session, initial_data.trial_plan, initial_data.paid_plan
    )
    await database_session.commit()

    _print_seed_result("Authorities", authority_result)
    _print_seed_result("Plans", plan_result)
    return 0


def _print_seed_result(row_kind: str, seed_result: SeedResult) -> None:
    # Names of authorities and plans are not personal data, so they may be
    # printed.
    print(
        f"{row_kind} inserted ({len(seed_result.inserted_names)}): "
        f"{', '.join(seed_result.inserted_names) or '-'}"
    )
    print(
        f"{row_kind} kept as they are ({len(seed_result.skipped_names)}): "
        f"{', '.join(seed_result.skipped_names) or '-'}"
    )
