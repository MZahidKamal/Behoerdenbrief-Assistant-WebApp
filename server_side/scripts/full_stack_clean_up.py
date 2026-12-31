"""Remove the users of the full-stack tests, or count all rows (TASKS T-358).

The full-stack tests use the database `postgres` of the local Supabase, which
also holds the data of the developer. So this script refuses every other
target, and it deletes only users with a reserved address
(`e2e-<run id>-<number>@full-stack-tests.example.com`): their rows, their logins
and their emails in Mailpit.

It runs inside the server container of the test stack, so no secret key leaves
the container. The image does not contain it; the Compose file mounts it:

    docker compose -f docker-compose.full-stack-tests.yml exec -T server \
        python /full_stack_tests/full_stack_clean_up.py delete

`delete` removes the test users of all runs, also of an interrupted one.
`count` only reads: the number of rows of each table and a short fingerprint
of their content. Neither prints a value of a row.

Three more commands only read for the tests: `trial-days` gives the days of the
active trial plan, or null, `accounts <address>` counts the users and the logins
with one reserved address, and `push-devices <address>` counts the push devices
of its account.
"""

import argparse
import asyncio
import json
import re
from typing import Any, Final
from uuid import UUID

import httpx
from sqlalchemy import ColumnElement, delete, func, or_, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app import database_models  # noqa: F401
from app.core.config import Settings, load_settings
from app.core.database import Base, create_database_engine, create_session_factory
from app.features.billing.repository import find_active_trial_plan

# Only this form is ever deleted. `example.com` is reserved for examples
# (RFC 2606). The registration refuses `example.test`.
_RESERVED_ADDRESS: Final = re.compile(
    r"e2e-[0-9a-f]{12}-[0-9]{1,3}@full-stack-tests\.example\.com"
)
_RESERVED_ADDRESS_START: Final = "e2e-"

LOCAL_HOSTS: Final = frozenset({"localhost", "127.0.0.1", "host.docker.internal"})
LOCAL_DATABASE_PORT: Final = 54322
LOCAL_SUPABASE_PORT: Final = 54321
LOCAL_MAILPIT_PORT: Final = 54324

REQUEST_TIMEOUT_SECONDS: Final = 10
PAGE_SIZE: Final = 200

# Triggers refuse a delete in these tables. The order is the order of the
# deletion: a table comes before the tables it points to.
PROTECTED_TABLE_NAMES: Final = (
    "llm_tool_calls",
    "token_usages",
    "admin_audit_logs",
    "mcp_access_tokens",
    "invoices",
    "subscriptions",
    "transactions",
)
# These rows name a file in the storage, which this script does not delete yet
# (TASKS T-361).
_FILE_TABLE_PATHS: Final = (
    ("letter_pages", "letter_id", "letters"),
    ("reply_documents", "letter_id", "letters"),
    ("data_export_files", "data_export_id", "data_exports"),
)
_COUNTED_SCHEMAS: Final = ("public", "auth", "storage")


class CleanUpRefusedError(Exception):
    """The clean-up must not run, or it cannot remove everything."""


def is_reserved_address(email: str) -> bool:
    """Check whether an address belongs to the full-stack tests.

    Args:
        email: The whole address.

    Returns:
        Whether it has exactly the reserved form.
    """
    return _RESERVED_ADDRESS.fullmatch(email) is not None


def check_target_is_local_test_stack(settings: Settings) -> None:
    """Refuse every target except the test stack with the local Supabase.

    Args:
        settings: The settings of the container.

    Raises:
        CleanUpRefusedError: The environment is not `test`, or an address is
            not the local one. The message holds no address and no password.
    """
    if settings.app_env != "test":
        raise CleanUpRefusedError("Refused: APP_ENV is not test.")

    database_url = make_url(settings.database_url.get_secret_value())
    # A `host` in the query would win over the checked host.
    if (
        database_url.host not in LOCAL_HOSTS
        or database_url.port != LOCAL_DATABASE_PORT
        or database_url.query
    ):
        raise CleanUpRefusedError("Refused: the database is not the local one.")

    supabase_url = settings.supabase_url
    if supabase_url.host not in LOCAL_HOSTS or supabase_url.port != LOCAL_SUPABASE_PORT:
        raise CleanUpRefusedError("Refused: Supabase is not the local one.")


async def delete_rows_of_test_users(session: AsyncSession) -> int:
    """Delete the test users and all their rows, in the open transaction.

    Args:
        session: The session. The caller commits it.

    Returns:
        The number of deleted users.

    Raises:
        CleanUpRefusedError: A test user has a stored file.
    """
    tables = Base.metadata.tables
    users = tables["users"]
    found_users = await session.execute(
        select(users.c.id, users.c.email).where(
            users.c.email.startswith(_RESERVED_ADDRESS_START, autoescape=True)
        )
    )
    emails_by_user_id: dict[UUID, str] = {
        user_id: email for user_id, email in found_users if is_reserved_address(email)
    }
    if not emails_by_user_id:
        return 0
    user_ids = list(emails_by_user_id)
    await _refuse_stored_files(session, user_ids)

    # Without this role the triggers stop the delete. It also turns off the
    # foreign keys, so it covers only the protected tables, and it ends with
    # the transaction at the latest. No table is changed for other sessions.
    await session.execute(text("SET LOCAL session_replication_role = replica"))
    conditions = _build_protected_conditions(user_ids)
    for table_name in PROTECTED_TABLE_NAMES:
        await session.execute(delete(tables[table_name]).where(conditions[table_name]))
    await session.execute(text("SET LOCAL session_replication_role = origin"))

    # From here on the foreign keys work: they delete the parts of a letter,
    # and a forgotten row stops the whole clean-up.
    letters = tables["letters"]
    permissions = tables["shared_identity_permissions"]
    await session.execute(delete(letters).where(letters.c.user_id.in_(user_ids)))
    await session.execute(
        delete(permissions).where(permissions.c.email.in_(emails_by_user_id.values()))
    )
    await session.execute(delete(users).where(users.c.id.in_(user_ids)))
    return len(user_ids)


async def _refuse_stored_files(session: AsyncSession, user_ids: list[UUID]) -> None:
    tables = Base.metadata.tables
    for table_name, column_name, owner_table_name in _FILE_TABLE_PATHS:
        owner_table = tables[owner_table_name]
        owner_ids = select(owner_table.c.id).where(owner_table.c.user_id.in_(user_ids))
        file_count = (
            await session.execute(
                select(func.count())
                .select_from(tables[table_name])
                .where(tables[table_name].c[column_name].in_(owner_ids))
            )
        ).scalar_one()
        if file_count:
            raise CleanUpRefusedError(
                f"Refused: {table_name} of a test user names stored files."
            )


def _build_protected_conditions(user_ids: list[UUID]) -> dict[str, ColumnElement[bool]]:
    # Which rows of each protected table belong to the test users.
    tables = Base.metadata.tables
    transactions = tables["transactions"]
    access_tokens = tables["mcp_access_tokens"]
    transaction_ids = select(transactions.c.id).where(
        transactions.c.user_id.in_(user_ids)
    )
    access_token_ids = select(access_tokens.c.id).where(
        access_tokens.c.created_by_admin_user_id.in_(user_ids)
    )
    conditions: dict[str, ColumnElement[bool]] = {
        table_name: or_(
            tables[table_name].c.transaction_id.in_(transaction_ids),
            tables[table_name].c.mcp_access_token_id.in_(access_token_ids),
        )
        for table_name in ("llm_tool_calls", "token_usages")
    }
    for table_name, column_name in (
        ("admin_audit_logs", "admin_user_id"),
        ("mcp_access_tokens", "created_by_admin_user_id"),
        ("invoices", "user_id"),
        ("subscriptions", "user_id"),
        ("transactions", "user_id"),
    ):
        conditions[table_name] = tables[table_name].c[column_name].in_(user_ids)
    return conditions


async def delete_logins_of_test_users(client: httpx.AsyncClient) -> int:
    """Delete the logins with a reserved address in Supabase Auth.

    Args:
        client: The client for the local Supabase, with the secret key.

    Returns:
        The number of deleted logins.
    """
    # First all pages, then the deletes: a delete moves the later pages.
    login_ids: list[UUID] = []
    page_number = 1
    while True:
        response = await client.get(
            "/auth/v1/admin/users", params={"page": page_number, "per_page": PAGE_SIZE}
        )
        response.raise_for_status()
        logins = response.json()["users"]
        if not logins:
            break
        login_ids += [
            UUID(login["id"])
            for login in logins
            if is_reserved_address(login.get("email") or "")
        ]
        page_number += 1

    for login_id in login_ids:
        response = await client.delete(f"/auth/v1/admin/users/{login_id}")
        response.raise_for_status()
    return len(login_ids)


async def delete_auth_log_entries_of_test_users(session: AsyncSession) -> int:
    """Delete what Supabase Auth has written about the test users in its log.

    Args:
        session: The session. The caller commits it.

    Returns:
        The number of deleted log entries.
    """
    deleted_ids = await session.scalars(
        text(
            "DELETE FROM auth.audit_log_entries "
            "WHERE payload ->> 'actor_username' ~ :pattern "
            "OR payload -> 'traits' ->> 'user_email' ~ :pattern RETURNING id"
        ),
        {"pattern": f"^{_RESERVED_ADDRESS.pattern}$"},
    )
    return len(deleted_ids.all())


async def delete_emails_of_test_users(client: httpx.AsyncClient) -> int:
    """Delete the emails in Mailpit that went only to reserved addresses.

    Args:
        client: The client for the local Mailpit.

    Returns:
        The number of deleted emails.
    """
    email_ids: list[str] = []
    start = 0
    while True:
        response = await client.get(
            "/api/v1/search",
            params={
                "query": f"to:{_RESERVED_ADDRESS_START}",
                "start": start,
                "limit": PAGE_SIZE,
            },
        )
        response.raise_for_status()
        emails: list[dict[str, Any]] = response.json()["messages"]
        if not emails:
            break
        email_ids += [
            email["ID"]
            for email in emails
            if email["To"]
            and all(
                is_reserved_address(receiver["Address"]) for receiver in email["To"]
            )
        ]
        start += PAGE_SIZE

    # Mailpit deletes ALL emails when the list is empty.
    if email_ids:
        response = await client.request(
            "DELETE", "/api/v1/messages", json={"IDs": email_ids}
        )
        response.raise_for_status()
    return len(email_ids)


async def count_all_rows(session: AsyncSession) -> dict[str, str]:
    """Count the rows of every table, with a fingerprint of their content.

    Args:
        session: The session. Nothing is changed.

    Returns:
        For each table the number of rows and the start of a hash over all of
        them, so a changed row shows too.
    """
    # The names come from the database itself, quoted by `format`.
    table_names = await session.scalars(
        text(
            "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables "
            "WHERE schemaname = ANY(:schemas) ORDER BY 1"
        ),
        {"schemas": list(_COUNTED_SCHEMAS)},
    )
    counts: dict[str, str] = {}
    for table_name in table_names.all():
        row_count, fingerprint = (
            await session.execute(
                text(
                    "SELECT count(*), left(md5(coalesce(string_agg(row_hash, '' "  # noqa: S608
                    "ORDER BY row_hash), '')), 12) FROM (SELECT md5(counted::text) "
                    f"AS row_hash FROM {table_name} AS counted) AS hashes"
                )
            )
        ).one()
        counts[table_name] = f"{row_count} {fingerprint}"
    return counts


async def read_trial_duration_days(session: AsyncSession) -> int | None:
    """Read how many days the free trial of a new user has.

    Args:
        session: The session. Nothing is changed.

    Returns:
        The days of the active trial plan, or `None` without such a plan.
    """
    trial_plan = await find_active_trial_plan(session)
    return None if trial_plan is None else trial_plan.trial_duration_days


async def count_accounts_of_address(
    session: AsyncSession, email: str
) -> dict[str, int]:
    """Count what a registration with an address has left in the database.

    Args:
        session: The session. Nothing is changed.
        email: A reserved address.

    Returns:
        The number of users and of logins in Supabase Auth.

    Raises:
        CleanUpRefusedError: The address is not a reserved one.
    """
    _refuse_foreign_address(email)
    row = (
        await session.execute(
            text(
                "SELECT (SELECT count(*) FROM public.users WHERE email = :email), "
                "(SELECT count(*) FROM auth.users WHERE email = :email)"
            ),
            {"email": email},
        )
    ).one()
    return {"users": row[0], "logins": row[1]}


async def count_push_devices_of_address(
    session: AsyncSession, email: str
) -> dict[str, int]:
    """Count the saved push devices of the account with an address.

    Args:
        session: The session. Nothing is changed.
        email: A reserved address.

    Returns:
        The number of devices. No address of a device is read.

    Raises:
        CleanUpRefusedError: The address is not a reserved one.
    """
    _refuse_foreign_address(email)
    device_count = await session.execute(
        text(
            "SELECT count(*) FROM public.push_subscriptions AS devices "
            "JOIN public.users AS owners ON owners.id = devices.user_id "
            "WHERE owners.email = :email"
        ),
        {"email": email},
    )
    return {"push_devices": device_count.scalar_one()}


def _refuse_foreign_address(email: str) -> None:
    if not is_reserved_address(email):
        raise CleanUpRefusedError("Refused: this is no address of the tests.")


async def _run_command(
    command: str, address: str | None, settings: Settings
) -> dict[str, Any]:
    engine = create_database_engine(settings.database_url)
    mailpit_client = httpx.AsyncClient(
        base_url=f"http://{settings.supabase_url.host}:{LOCAL_MAILPIT_PORT}",
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    supabase_client = httpx.AsyncClient(
        base_url=str(settings.supabase_url),
        headers={"apikey": settings.supabase_secret_key.get_secret_value()},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    try:
        async with (
            mailpit_client,
            supabase_client,
            create_session_factory(engine)() as session,
        ):
            if command == "trial-days":
                return {"trial_days": await read_trial_duration_days(session)}
            if command == "accounts":
                return dict(await count_accounts_of_address(session, address or ""))
            if command == "push-devices":
                return dict(await count_push_devices_of_address(session, address or ""))
            if command == "count":
                response = await mailpit_client.get("/api/v1/messages?limit=1")
                response.raise_for_status()
                counts = await count_all_rows(session)
                return {**counts, "mailpit": str(response.json()["total"])}

            deleted_users = await delete_rows_of_test_users(session)
            await session.commit()
            deleted_logins = await delete_logins_of_test_users(supabase_client)
            deleted_emails = await delete_emails_of_test_users(mailpit_client)
            # Last, because the delete of a login writes a log entry too.
            deleted_log_entries = await delete_auth_log_entries_of_test_users(session)
            await session.commit()
            return {
                "deleted_users": deleted_users,
                "deleted_logins": deleted_logins,
                "deleted_emails": deleted_emails,
                "deleted_auth_log_entries": deleted_log_entries,
            }
    finally:
        await engine.dispose()


def main() -> None:
    """Read the command line, check the target and run the command."""
    parser = argparse.ArgumentParser(description="Clean up after full-stack tests.")
    parser.add_argument(
        "command",
        choices=("delete", "count", "trial-days", "accounts", "push-devices"),
    )
    parser.add_argument("address", nargs="?")
    arguments = parser.parse_args()

    settings = load_settings(environment_file=None)
    check_target_is_local_test_stack(settings)
    result = asyncio.run(_run_command(arguments.command, arguments.address, settings))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
