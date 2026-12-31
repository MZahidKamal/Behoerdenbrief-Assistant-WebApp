"""Seed data: insert the initial rows of `seed/initial_data.toml` (DATA_MODEL §12).

The seed inserts only rows that do not exist yet and never updates or deletes
a row, so changes made by admin are kept (MEMORY D-031). It writes no admin
audit entry: `admin_audit_logs.admin_user_id` needs an admin, and the seed
runs without one (DATA_MODEL §3.10).

Every authority and every knowledge source has a fixed seed key. Its record in
`seed_records` says that it was inserted or found once, so it never comes back
after an admin renamed or deleted it. A plan is found only by its type: an
admin can rename a plan, and then the next deployment would add the old one
again.
"""

import tomllib
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)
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
from app.features.initial_data import repository as initial_data_repository
from app.features.knowledge import repository as knowledge_repository
from app.features.knowledge.constants import (
    RECRAWL_INTERVAL_DEFAULT_DAYS,
    RECRAWL_INTERVAL_SETTING_KEY,
)
from app.initial_knowledge_sources import (
    SEED_FOLDER_CONTEXT_KEY,
    AuthoritySeedKey,
    InitialTextBlock,
    InitialWebPage,
    insert_missing_knowledge_sources,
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

    Attributes:
        seed_key: The fixed key of this authority, such as
            `authority:jobcenter`. It never changes, also when the name does.
    """

    model_config = ConfigDict(extra="forbid")

    seed_key: AuthoritySeedKey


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


def _refuse_doubles(what: str, values: Iterable[object]) -> None:
    double_values = [value for value, count in Counter(values).items() if count > 1]
    if double_values:
        raise ValueError(f"The seed file has {what} twice: {double_values}")


class InitialData(BaseModel):
    """The content of the seed file.

    Attributes:
        authorities: The launch authorities (RAG §3.1).
        trial_plan: The free trial.
        paid_plan: The paid plan with its first price.
        web_pages: The web pages that the crawler reads (RAG §3.2).
        text_blocks: Our own texts (RAG §3.2).
    """

    model_config = ConfigDict(extra="forbid")

    authorities: list[InitialAuthority]
    trial_plan: InitialTrialPlan
    paid_plan: InitialPaidPlan
    web_pages: list[InitialWebPage] = []
    text_blocks: list[InitialTextBlock] = []

    @model_validator(mode="after")
    def require_entries_that_fit_together(self) -> Self:
        """Refuse doubles and a source that does not fit its authority."""
        knowledge_sources = [*self.web_pages, *self.text_blocks]
        _refuse_doubles(
            "a seed key",
            [authority.seed_key for authority in self.authorities]
            + [knowledge_source.seed_key for knowledge_source in knowledge_sources],
        )
        # The database compares the names without upper and lower case too.
        _refuse_doubles(
            "the name of an authority",
            (authority.display_name.lower() for authority in self.authorities),
        )
        _refuse_doubles(
            "an address of an authority",
            ((page.authority, page.source_url) for page in self.web_pages),
        )
        _refuse_doubles(
            "a text title of an authority",
            ((text.authority, text.title) for text in self.text_blocks),
        )

        authority_seed_keys = {authority.seed_key for authority in self.authorities}
        for knowledge_source in knowledge_sources:
            if knowledge_source.authority not in authority_seed_keys:
                raise ValueError(
                    f"The authority of {knowledge_source.seed_key} is unknown."
                )
            _, authority_key_name = knowledge_source.authority.split(":")
            if not knowledge_source.seed_key.startswith(
                f"source:{authority_key_name}:"
            ):
                raise ValueError(
                    f"The key {knowledge_source.seed_key} names another authority."
                )
        return self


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
        pydantic.ValidationError: A value breaks a rule, a key is unknown, or a
            text file is missing.
    """
    with seed_file_path.open("rb") as seed_file:
        seed_content = tomllib.load(seed_file)
    # The text blocks are files next to the seed file.
    return InitialData.model_validate(
        seed_content, context={SEED_FOLDER_CONTEXT_KEY: seed_file_path.parent}
    )


async def insert_missing_authorities(
    database_session: AsyncSession, authorities: Sequence[InitialAuthority]
) -> SeedResult:
    """Insert each authority whose seed key has no record yet.

    An authority that exists already with this name, case ignored, only gets
    its record. An existing row is never changed. The caller commits.

    Args:
        database_session: The session to insert with.
        authorities: The authorities of the seed file.

    Returns:
        The inserted and the skipped names.
    """
    recorded_row_ids = await initial_data_repository.list_recorded_row_ids(
        database_session
    )
    inserted_names: list[str] = []
    skipped_names: list[str] = []
    for authority in authorities:
        if authority.seed_key in recorded_row_ids:
            skipped_names.append(authority.display_name)
            continue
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
            authority_id = await authorities_repository.get_authority_id_by_name(
                database_session, authority.display_name
            )
            skipped_names.append(authority.display_name)
        else:
            authority_id = created_authority.id
            inserted_names.append(authority.display_name)
        await initial_data_repository.create_seed_record(
            database_session, seed_key=authority.seed_key, row_id=authority_id
        )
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
    source_result = await insert_missing_knowledge_sources(
        database_session, [*initial_data.text_blocks, *initial_data.web_pages]
    )
    is_interval_new = await knowledge_repository.insert_missing_application_setting(
        database_session,
        RECRAWL_INTERVAL_SETTING_KEY,
        default_value=RECRAWL_INTERVAL_DEFAULT_DAYS,
    )
    plan_result = await insert_missing_plans(
        database_session, initial_data.trial_plan, initial_data.paid_plan
    )
    await database_session.commit()

    _print_names("Authorities inserted", authority_result.inserted_names)
    _print_names("Authorities kept as they are", authority_result.skipped_names)
    _print_names("Knowledge sources inserted", source_result.inserted_keys)
    _print_names("Knowledge sources kept as they are", source_result.skipped_keys)
    _print_names(
        "Knowledge sources left out, their authority is gone",
        source_result.left_out_keys,
    )
    print(
        f"Setting {RECRAWL_INTERVAL_SETTING_KEY}: "
        f"{'inserted' if is_interval_new else 'kept as it is'}"
    )
    _print_names("Plans inserted", plan_result.inserted_names)
    _print_names("Plans kept as they are", plan_result.skipped_names)
    return 0


def _print_names(label: str, names: Sequence[str]) -> None:
    # Names of authorities and plans and seed keys are not personal data, so
    # they may be printed.
    print(f"{label} ({len(names)}): {', '.join(names) or '-'}")
