"""Developer commands, for example make a user an admin or run the local MCP server.

Start them from `server_side/` (ARCHITECTURE §12.2):

    uv run python -m app.command_line                  # list all commands
    uv run python -m app.command_line <name> [options] # run one command

Each command is one `DeveloperCommand` in `DEVELOPER_COMMANDS`. Listing the
commands needs no settings, so it works without a `.env` file. A command that
needs the settings loads them itself.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.config import InvalidSettingsError

if TYPE_CHECKING:
    from datetime import datetime

    from pydantic import SecretStr
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from app.core.identity_data_retention import IdentityDataRetention
    from app.initial_data_seed import InitialData
    from app.integrations.email.base import EmailSender
    from app.integrations.payment.base import PaymentAdapter

# The one email of `send_test_email`. It holds nothing about a person.
TEST_EMAIL_SUBJECT = "Test email"
TEST_EMAIL_TEXT = (
    "This is a test email of the app. Somebody checks the email settings.\n"
    "You do not need to do anything.\n"
)

# The program name in the help text, so it shows the real way to start it.
PROGRAM_NAME = "python -m app.command_line"

# The frontend generates its API types from this file (RULES §5). The path is
# found from this file's place (`server_side/app/`), so the command works from
# any working directory.
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OPENAPI_OUTPUT_PATH = (
    REPOSITORY_ROOT / "client_side" / "lib" / "api" / "openapi.json"
)

# The seed file (DATA_MODEL §12), found from this file's place: `server_side/`
# locally and `/app/` in the image, so the command works from any directory.
SERVER_SIDE_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SEED_FILE_PATH = SERVER_SIDE_ROOT / "seed" / "initial_data.toml"


@dataclass(frozen=True)
class DeveloperCommand:
    """One developer command.

    Attributes:
        name: The name to type, in snake_case, for example
            `export_openapi_schema` (ARCHITECTURE §12.2).
        description: One short line for the list of commands.
        add_arguments: Adds the command's own options (for example
            `--email`) to its parser.
        run: Does the work with the read options. Returns the exit code:
            0 means success, any other number means failure.
    """

    name: str
    description: str
    add_arguments: Callable[[argparse.ArgumentParser], None]
    run: Callable[[argparse.Namespace], int]


def _add_export_openapi_schema_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OPENAPI_OUTPUT_PATH,
        help="Where to write the file. Default: client_side/lib/api/openapi.json",
    )


def export_openapi_schema(parsed_arguments: argparse.Namespace) -> int:
    """Write the OpenAPI document of the API to a file, without a server.

    The app is only built in memory and asked for its schema. The frontend
    turns the file into TypeScript types (RULES §5, ARCHITECTURE §12.2).

    Args:
        parsed_arguments: The read options; `output` is the file path.

    Returns:
        0 when the file is written, 1 when a setting is missing or wrong.
    """
    # Import here, not at the top: listing the commands must work without
    # settings, but building the app needs them.
    from app.main import create_app

    # Build the app. Without correct settings it cannot be built; show the
    # short message (it never contains values), not a long traceback.
    try:
        application = create_app()
    except InvalidSettingsError as error:
        print(f"Cannot build the app: {error}", file=sys.stderr)
        return 1

    # Write readable JSON. Always "\n" line endings, also on Windows, so a
    # check on Linux (CI) sees no difference. "ü" stays readable.
    output_path: Path = parsed_arguments.output
    openapi_document = json.dumps(application.openapi(), indent=2, ensure_ascii=False)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(openapi_document + "\n", encoding="utf-8", newline="\n")

    print(f"Wrote the OpenAPI document to {output_path}.")
    return 0


def _add_promote_user_to_admin_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--email", required=True, help="The login email of the account."
    )


async def promote_user_to_admin_by_email(
    database_session: AsyncSession, email: str
) -> int:
    """Give one active account the role `admin` (ARCHITECTURE §7.7).

    No message shows the email or other personal data.

    Args:
        database_session: The session to read and change the account with.
        email: The login email, as typed.

    Returns:
        0 when the account is an admin now or was one already; 1 when no
        account has this email, it is not active, or it changed meanwhile.
    """
    # Import here, not at the top: listing the commands needs no settings.
    from app.features.users.constants import AccountStatus, UserRole
    from app.features.users.repository import (
        get_user_by_email,
        update_role_of_active_user,
    )

    # The email column is always lowercase, as in the users service.
    user = await get_user_by_email(database_session, email.lower())
    if user is None:
        print("No account with this email.", file=sys.stderr)
        return 1
    if user.account_status != AccountStatus.ACTIVE:
        print(
            "Only an active account can become an admin. "
            f"This account is {user.account_status}.",
            file=sys.stderr,
        )
        return 1
    if user.role == UserRole.ADMIN:
        print("The account is already an admin.")
        return 0

    role_changed = await update_role_of_active_user(
        database_session, user.id, UserRole.USER, UserRole.ADMIN
    )
    if not role_changed:
        print(
            "The account changed while the command ran. Run it again.",
            file=sys.stderr,
        )
        return 1
    await database_session.commit()
    print(
        "The account is now an admin. "
        "It must set up 2FA before it can open the admin panel."
    )
    return 0


async def _promote_user_to_admin_with_new_engine(
    database_url: SecretStr, email: str
) -> int:
    from app.core.database import create_database_engine, create_session_factory

    database_engine = create_database_engine(database_url)
    try:
        async with create_session_factory(database_engine)() as database_session:
            return await promote_user_to_admin_by_email(database_session, email)
    finally:
        # Close the pooled connections before `asyncio.run` ends its loop.
        await database_engine.dispose()


def promote_user_to_admin(parsed_arguments: argparse.Namespace) -> int:
    """Make the account with the given email an admin (ARCHITECTURE §7.7).

    Args:
        parsed_arguments: The read options; `email` is the login email.

    Returns:
        0 when the account is an admin now or was one already; 1 when a
        setting is missing or wrong, or the account cannot become an admin.
    """
    from app.core.config import get_settings

    # Without correct settings there is no database address. Show the short
    # message (it never contains values), not a long traceback.
    try:
        settings = get_settings()
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1

    return asyncio.run(
        _promote_user_to_admin_with_new_engine(
            settings.database_url, parsed_arguments.email
        )
    )


def _add_allow_shared_identity_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--email", required=True, help="The email that the person will register with."
    )


async def allow_shared_identity_for_email(
    database_session: AsyncSession, email: str, now: datetime
) -> int:
    """Let one email register with the identity of another account (PRD A-07).

    For a real other person with the same name and date of birth. No message
    shows the email or tells anything about the other account (MEMORY D-375).

    Args:
        database_session: The session to read and write with.
        email: The email, as typed.
        now: The current time. The permission starts then.

    Returns:
        0 when the permission is saved or renewed; 1 when the email is not
        valid or has an account already.
    """
    # Import here, not at the top: listing the commands needs no settings.
    from pydantic import TypeAdapter, ValidationError

    from app.features.users.constants import SHARED_IDENTITY_PERMISSION_LIFETIME
    from app.features.users.repository import (
        get_user_by_email,
        save_shared_identity_permission,
    )
    from app.features.users.schemas import EmailAddress

    # The same form as in the registration, or the two would not match. The
    # text of the error can show the email.
    try:
        checked_email: str = TypeAdapter(EmailAddress).validate_python(email)
    except ValidationError:
        print("The email address is not valid. Nothing was changed.", file=sys.stderr)
        return 1
    lowercase_email = checked_email.lower()

    # Save first, then look for an account. A registration that uses the
    # permission at this moment holds its lock, so its account is found.
    await save_shared_identity_permission(
        database_session, lowercase_email, now + SHARED_IDENTITY_PERMISSION_LIFETIME
    )
    if await get_user_by_email(database_session, lowercase_email) is not None:
        await database_session.rollback()
        print(
            "An account with this email exists already. Nothing was changed.",
            file=sys.stderr,
        )
        return 1
    await database_session.commit()
    print(
        "The permission is saved. This email can register one time in the next "
        f"{SHARED_IDENTITY_PERMISSION_LIFETIME.days} days, also when the name and "
        "the date of birth belong to another account."
    )
    return 0


async def _allow_shared_identity_with_new_engine(
    database_url: SecretStr, email: str
) -> int:
    from app.core.database import create_database_engine, create_session_factory
    from app.core.date_and_time import SystemClock

    database_engine = create_database_engine(database_url)
    try:
        async with create_session_factory(database_engine)() as database_session:
            return await allow_shared_identity_for_email(
                database_session, email, SystemClock().now()
            )
    finally:
        # Close the pooled connections before `asyncio.run` ends its loop.
        await database_engine.dispose()


def allow_shared_identity(parsed_arguments: argparse.Namespace) -> int:
    """Save a permission in the database of the settings.

    Args:
        parsed_arguments: The read options; `email` is the email.

    Returns:
        0 when the permission is saved; 1 when a setting is missing or wrong,
        the email is not valid, or it has an account already.
    """
    from app.core.config import get_settings

    # Without correct settings there is no database address. Show the short
    # message (it never contains values), not a long traceback.
    try:
        settings = get_settings()
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1

    return asyncio.run(
        _allow_shared_identity_with_new_engine(
            settings.database_url, parsed_arguments.email
        )
    )


def _add_seed_initial_data_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--seed-file",
        type=Path,
        default=DEFAULT_SEED_FILE_PATH,
        help="The seed file. Default: server_side/seed/initial_data.toml",
    )


async def _seed_initial_data_with_new_engine(
    database_url: SecretStr, initial_data: InitialData
) -> int:
    from app.core.database import create_database_engine, create_session_factory
    from app.initial_data_seed import seed_initial_data_into_database

    database_engine = create_database_engine(database_url)
    try:
        async with create_session_factory(database_engine)() as database_session:
            return await seed_initial_data_into_database(database_session, initial_data)
    finally:
        # Close the pooled connections before `asyncio.run` ends its loop.
        await database_engine.dispose()


def seed_initial_data(parsed_arguments: argparse.Namespace) -> int:
    """Insert the missing seed rows of the seed file (DATA_MODEL §12).

    The file is read and checked first, so a broken file is found without
    settings and before any database connection.

    Args:
        parsed_arguments: The read options; `seed_file` is the file path.

    Returns:
        0 when the missing rows are inserted; 1 when the file cannot be read,
        is not valid TOML, or breaks a rule, or a setting is missing or wrong.
    """
    import tomllib

    from pydantic import ValidationError

    from app.core.config import get_settings
    from app.initial_data_seed import load_initial_data

    # Read and check the file. The messages name the place and the rule, never
    # the values. Only a rule between entries has no place, so its message names
    # the keys, names or addresses that do not fit. They are all public.
    seed_file_path: Path = parsed_arguments.seed_file
    try:
        initial_data = load_initial_data(seed_file_path)
    except OSError:
        print(f"Cannot read the seed file {seed_file_path}.", file=sys.stderr)
        return 1
    except tomllib.TOMLDecodeError as error:
        print(f"The seed file is not valid TOML: {error}", file=sys.stderr)
        return 1
    except ValidationError as error:
        rule_breaks = "; ".join(
            f"{'.'.join(str(part) for part in detail['loc']) or 'whole file'}: "
            f"{detail['msg']}"
            for detail in error.errors(include_url=False, include_input=False)
        )
        print(f"The seed file breaks a rule: {rule_breaks}", file=sys.stderr)
        return 1

    # Without correct settings there is no database address. Show the short
    # message (it never contains values), not a long traceback.
    try:
        settings = get_settings()
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1

    return asyncio.run(
        _seed_initial_data_with_new_engine(settings.database_url, initial_data)
    )


def _add_no_arguments(parser: argparse.ArgumentParser) -> None:
    # For the commands without options.
    pass


async def start_missing_trials_in_database(
    database_session: AsyncSession, now: datetime
) -> int:
    """Start a trial for every active account that never got one.

    For accounts from before the trials existed, or from a time without an
    active trial plan (DATA_MODEL §5). A second run changes nothing. The
    messages show only numbers.

    Args:
        database_session: The session to read and write with.
        now: The current time. The trials start then.

    Returns:
        0 when all missing trials are started; 1 without an active trial plan.
    """
    # Import here, not at the top: listing the commands needs no settings.
    from app.features.billing.service import (
        NoActiveTrialPlanError,
        start_missing_trials,
    )
    from app.features.users.repository import list_first_time_active_user_ids

    user_ids = await list_first_time_active_user_ids(database_session)
    try:
        started_count = await start_missing_trials(database_session, user_ids, now)
    except NoActiveTrialPlanError:
        print("No trial plan is active. Nothing was changed.", file=sys.stderr)
        return 1
    await database_session.commit()
    print(f"Started trials: {started_count}.")
    return 0


async def _start_missing_trials_with_new_engine(database_url: SecretStr) -> int:
    from app.core.database import create_database_engine, create_session_factory
    from app.core.date_and_time import SystemClock

    database_engine = create_database_engine(database_url)
    try:
        async with create_session_factory(database_engine)() as database_session:
            return await start_missing_trials_in_database(
                database_session, SystemClock().now()
            )
    finally:
        # Close the pooled connections before `asyncio.run` ends its loop.
        await database_engine.dispose()


def run_start_missing_trials(parsed_arguments: argparse.Namespace) -> int:
    """Start the missing trials in the database of the settings.

    Args:
        parsed_arguments: The read options. This command has none.

    Returns:
        0 when all missing trials are started; 1 without an active trial plan,
        or when a setting is missing or wrong.
    """
    from app.core.config import get_settings

    # Without correct settings there is no database address. Show the short
    # message (it never contains values), not a long traceback.
    try:
        settings = get_settings()
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1

    return asyncio.run(_start_missing_trials_with_new_engine(settings.database_url))


async def set_missing_identity_data_periods_in_database(
    database_session: AsyncSession, retention: IdentityDataRetention
) -> int:
    """Give deleted accounts without a last day of their identity data its day.

    For accounts that were deleted before the rule existed (SECURITY §16.4). It
    deletes nothing, and a second run changes nothing. The messages show only
    numbers.

    Args:
        database_session: The session to read and write with.
        retention: How long the identity data stays.

    Returns:
        0 when every deleted account has its last day; 1 when an account has
        no day of the deletion, so nobody can count its period.
    """
    # Import here, not at the top: listing the commands needs no settings.
    from app.features.users.account_deletion_service import (
        set_missing_identity_data_periods,
    )

    result = await set_missing_identity_data_periods(database_session, retention)
    await database_session.commit()
    print(f"Deleted accounts with a new last day: {result.changed_count}.")
    if result.unclear_count > 0:
        print(
            f"Deleted accounts without a day of deletion: {result.unclear_count}. "
            "Check them by hand.",
            file=sys.stderr,
        )
        return 1
    return 0


async def _set_missing_identity_data_periods_with_new_engine(
    database_url: SecretStr, retention: IdentityDataRetention
) -> int:
    from app.core.database import create_database_engine, create_session_factory

    database_engine = create_database_engine(database_url)
    try:
        async with create_session_factory(database_engine)() as database_session:
            return await set_missing_identity_data_periods_in_database(
                database_session, retention
            )
    finally:
        # Close the pooled connections before `asyncio.run` ends its loop.
        await database_engine.dispose()


def run_set_missing_identity_data_periods(parsed_arguments: argparse.Namespace) -> int:
    """Set the missing last days in the database of the settings.

    Args:
        parsed_arguments: The read options. This command has none.

    Returns:
        0 when every deleted account has its last day; 1 when an account has
        no day of the deletion, or when a setting is missing or wrong.
    """
    from app.core.config import get_settings
    from app.core.identity_data_retention import IdentityDataRetention

    # Without correct settings there is no database address. Show the short
    # message (it never contains values), not a long traceback.
    try:
        settings = get_settings()
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1

    return asyncio.run(
        _set_missing_identity_data_periods_with_new_engine(
            settings.database_url, IdentityDataRetention.from_settings(settings)
        )
    )


async def reindex_all_sources_in_database(database_session: AsyncSession) -> int:
    """Let the worker index and embed every knowledge source again (RAG §10).

    It sends no task and needs no Redis: the job for stuck work finds the
    waiting sources. The messages show only numbers.

    Args:
        database_session: The session to read and write with.

    Returns:
        0, also when there is no source.
    """
    # Import here, not at the top: listing the commands needs no settings.
    from app.features.knowledge.upkeep_service import restart_all_sources

    restart_counts = await restart_all_sources(database_session)
    await database_session.commit()
    print(
        f"Sources that wait now: {restart_counts.restarted}. "
        f"Waited already: {restart_counts.already_waiting}. "
        f"Left out, because the worker reads them now: {restart_counts.processing}."
    )
    return 0


async def _reindex_all_sources_with_new_engine(database_url: SecretStr) -> int:
    from app.core.database import create_database_engine, create_session_factory

    database_engine = create_database_engine(database_url)
    try:
        async with create_session_factory(database_engine)() as database_session:
            return await reindex_all_sources_in_database(database_session)
    finally:
        # Close the pooled connections before `asyncio.run` ends its loop.
        await database_engine.dispose()


def run_reindex_all_sources(parsed_arguments: argparse.Namespace) -> int:
    """Index all knowledge sources again in the database of the settings.

    Args:
        parsed_arguments: The read options. This command has none.

    Returns:
        0 when the sources wait for the worker; 1 when a setting is missing
        or wrong.
    """
    from app.core.config import get_settings

    # Without correct settings there is no database address. Show the short
    # message (it never contains values), not a long traceback.
    try:
        settings = get_settings()
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1

    return asyncio.run(_reindex_all_sources_with_new_engine(settings.database_url))


def start_reencryption(parsed_arguments: argparse.Namespace) -> int:
    """Send the task that gives all values and files the current key.

    It only sends the task (SECURITY §5.3). The worker writes the result into
    its log.

    Args:
        parsed_arguments: The read options. This command has none.

    Returns:
        0 when the task is in the queue; 1 when Redis cannot be reached, or
        when a setting is missing or wrong.
    """
    # Import here, not at the top: listing the commands needs no settings.
    from kombu.exceptions import OperationalError

    try:
        from app.worker.celery_app import REENCRYPT_TASK_NAME, celery_app
        from app.worker.task_sender import CeleryTaskSender
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1

    try:
        asyncio.run(CeleryTaskSender(celery_app).send_task(REENCRYPT_TASK_NAME))
    except OperationalError:
        # Not the text of the error: it can show the address of Redis.
        print("Redis cannot be reached. Nothing was started.", file=sys.stderr)
        return 1
    print("The re-encryption is in the queue. The worker logs the result.")
    return 0


def create_vapid_keys(parsed_arguments: argparse.Namespace) -> int:
    """Print a new key pair for Web Push (ARCHITECTURE §12.4).

    It saves the keys nowhere and needs no settings. A new pair ends every
    subscription that was made with the old one.

    Args:
        parsed_arguments: The read options. This command has none.

    Returns:
        Always 0.
    """
    # Import here, not at the top: listing the commands stays fast.
    from app.integrations.web_push.vapid import create_vapid_key_texts

    public_key, private_key = create_vapid_key_texts()
    print("Copy these lines now. They are shown only this one time.")
    print("server_side/.env (the second line is secret):")
    print(f"VAPID_PUBLIC_KEY={public_key}")
    print(f"VAPID_PRIVATE_KEY={private_key.get_secret_value()}")
    print("client_side/.env.local (the same public key):")
    print(f"NEXT_PUBLIC_VAPID_PUBLIC_KEY={public_key}")
    print("Set VAPID_SUBJECT in server_side/.env too, for example mailto: and a")
    print("contact address. All three VAPID settings are set, or none.")
    return 0


def _add_send_test_email_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--really-send",
        action="store_true",
        help="Send a real email. Without it, Mailjet only checks the email.",
    )


async def send_test_email_to_recipient(
    sender: EmailSender, recipient_address: str
) -> int:
    """Send the one fixed test email and print what happened.

    Args:
        sender: The real sender, or a fake in tests.
        recipient_address: The person who gets the email.

    Returns:
        0 when the email was accepted; 1 otherwise. Nothing that is printed
        holds the address.
    """
    # Import here, not at the top: listing the commands stays fast.
    from app.integrations.email.base import EmailMessage, EmailOutcome

    result = await sender.send_email(
        EmailMessage(
            recipient_address=recipient_address,
            subject=TEST_EMAIL_SUBJECT,
            text=TEST_EMAIL_TEXT,
        )
    )
    if result.outcome == EmailOutcome.ACCEPTED:
        print("Mailjet has accepted the email.")
        return 0
    print(
        f"Not accepted: {result.outcome.value}. "
        f"Error code: {result.error_code or 'none'}.",
        file=sys.stderr,
    )
    return 1


def send_test_email(parsed_arguments: argparse.Namespace) -> int:
    """Check the email settings with one fixed text (ARCHITECTURE §12.2).

    The recipient is typed in the terminal. As an argument, the address would
    stay in the history of the shell and in the list of the processes.

    Args:
        parsed_arguments: The read options. `really_send` sends a real email;
            without it, Mailjet only checks the email (sandbox).

    Returns:
        0 when the email was accepted; 1 when it was not, when email is off, or
        when a setting is missing or wrong.
    """
    from app.core.config import get_settings
    from app.core.date_and_time import SystemClock
    from app.integrations.email.mailjet import create_email_sender

    try:
        settings = get_settings()
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1

    is_sandbox = not parsed_arguments.really_send
    sender = create_email_sender(settings, SystemClock(), is_sandbox=is_sandbox)
    if sender is None:
        print("Email is off: the Mailjet settings are not set.", file=sys.stderr)
        return 1

    print(
        "Sandbox: nothing is sent." if is_sandbox else "This sends one real email.",
        flush=True,
    )
    return asyncio.run(
        send_test_email_to_recipient(sender, input("Recipient: ").strip())
    )


def _add_create_missing_stripe_prices_arguments(
    parser: argparse.ArgumentParser,
) -> None:
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help=(
            "First give every failed price a new chance. Repair the reason before: "
            "it is in the log of the worker."
        ),
    )


async def create_missing_stripe_prices_in_database(
    session_factory: async_sessionmaker[AsyncSession],
    payment_adapter: PaymentAdapter,
    *,
    retry_failed: bool,
) -> int:
    """Create the missing prices in Stripe and print only counts.

    Args:
        session_factory: Gives the short sessions of the run.
        payment_adapter: The real adapter, or a fake in tests.
        retry_failed: Whether the failed prices get a new chance first.

    Returns:
        0 when no price is left; 1 when one was refused or has to wait.
    """
    from app.features.billing.stripe_price_service import (
        create_missing_prices,
        retry_failed_prices,
    )

    if retry_failed:
        retried_count = await retry_failed_prices(session_factory)
        print(f"Failed prices that get a new chance: {retried_count}.")
    run = await create_missing_prices(session_factory, payment_adapter)
    print(
        f"Prices that Stripe knows now: {run.synced_count}. "
        f"Refused: {run.failed_count}. "
        f"Waiting for the next run: {run.temporary_problem_count}."
    )
    if run.stop_reason is not None:
        print(f"The run stopped early: {run.stop_reason.value}.", file=sys.stderr)
    has_problem = run.failed_count or run.temporary_problem_count or run.stop_reason
    return 1 if has_problem else 0


async def _create_missing_stripe_prices_with_new_engine(
    database_url: SecretStr, payment_adapter: PaymentAdapter, *, retry_failed: bool
) -> int:
    from app.core.database import create_database_engine, create_session_factory

    database_engine = create_database_engine(database_url)
    try:
        return await create_missing_stripe_prices_in_database(
            create_session_factory(database_engine),
            payment_adapter,
            retry_failed=retry_failed,
        )
    finally:
        # Close the pooled connections before `asyncio.run` ends its loop.
        await database_engine.dispose()


def run_create_missing_stripe_prices(parsed_arguments: argparse.Namespace) -> int:
    """Create the missing prices now, without waiting for the hourly job.

    Args:
        parsed_arguments: The read options. `retry_failed` gives the failed
            prices a new chance.

    Returns:
        0 when no price is left; 1 when one is left, when payments are off, or
        when a setting is missing or wrong.
    """
    from app.core.config import get_settings
    from app.core.logging import configure_logging
    from app.integrations.payment.stripe_payment import create_payment_adapter

    try:
        settings = get_settings()
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1

    payment_adapter = create_payment_adapter(settings)
    if payment_adapter is None:
        print("Payments are off: STRIPE_SECRET_KEY is not set.", file=sys.stderr)
        return 1

    # The reason of a refused price is a log line. The setup also keeps the lines
    # of the Stripe package out.
    configure_logging(settings, log_stream=sys.stderr)
    return asyncio.run(
        _create_missing_stripe_prices_with_new_engine(
            settings.database_url,
            payment_adapter,
            retry_failed=parsed_arguments.retry_failed,
        )
    )


def run_mcp_server_local(parsed_arguments: argparse.Namespace) -> int:
    """Serve one local MCP client over standard input and output.

    The client starts this command by itself. Nothing here may print to standard
    output, because it belongs to the protocol (ARCHITECTURE §7.12).

    Args:
        parsed_arguments: The read options. This command has none.

    Returns:
        0 when the client has closed the connection; 1 in production, or when a
        setting is missing or wrong.
    """
    from app.core.config import get_settings

    try:
        settings = get_settings()
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1

    # There is no access token over stdio. So this comes before everything
    # else, also before any database connection (SECURITY §10a.2).
    if settings.app_env == "production":
        print(
            "The local MCP server does not start in production, because it has "
            "no access token.",
            file=sys.stderr,
        )
        return 1

    # Only now, because these modules load the whole AI part of the app.
    from app.core.logging import configure_logging
    from app.mcp_server.local_command import serve_local_mcp_client

    configure_logging(settings, log_stream=sys.stderr)
    asyncio.run(serve_local_mcp_client(settings))
    return 0


# All real commands. Later tasks add one entry each.
DEVELOPER_COMMANDS: tuple[DeveloperCommand, ...] = (
    DeveloperCommand(
        name="export_openapi_schema",
        description="Write the OpenAPI document to client_side/lib/api/openapi.json.",
        add_arguments=_add_export_openapi_schema_arguments,
        run=export_openapi_schema,
    ),
    DeveloperCommand(
        name="promote_user_to_admin",
        description="Give an active account the admin role (by its email).",
        add_arguments=_add_promote_user_to_admin_arguments,
        run=promote_user_to_admin,
    ),
    DeveloperCommand(
        name="allow_shared_identity",
        description=(
            "Let an email register one time with the name and the date of birth "
            "of another account. First check the case by hand (SECURITY §5.4)."
        ),
        add_arguments=_add_allow_shared_identity_arguments,
        run=allow_shared_identity,
    ),
    DeveloperCommand(
        name="seed_initial_data",
        description="Insert the missing seed rows (only rows that do not exist).",
        add_arguments=_add_seed_initial_data_arguments,
        run=seed_initial_data,
    ),
    DeveloperCommand(
        name="start_missing_trials",
        description="Start a trial for every active account that never got one.",
        add_arguments=_add_no_arguments,
        run=run_start_missing_trials,
    ),
    DeveloperCommand(
        name="set_missing_identity_data_periods",
        description=(
            "Save how long the identity data stays, for deleted accounts where "
            "this day is missing. It deletes nothing."
        ),
        add_arguments=_add_no_arguments,
        run=run_set_missing_identity_data_periods,
    ),
    DeveloperCommand(
        name="reindex_all_sources",
        description=(
            "Index all knowledge sources again. This costs money: "
            "every source is embedded again. Do not use it on a live system "
            "before letters have their own worker or queue: up to 100 sources "
            "stand in the queue before the next letter."
        ),
        add_arguments=_add_no_arguments,
        run=run_reindex_all_sources,
    ),
    DeveloperCommand(
        name="start_reencryption",
        description=(
            "Give all encrypted values and files the current key, in the "
            "background. First read SECURITY §5.3."
        ),
        add_arguments=_add_no_arguments,
        run=start_reencryption,
    ),
    DeveloperCommand(
        name="create_vapid_keys",
        description="Print a new key pair for Web Push, one time. It saves nothing.",
        add_arguments=_add_no_arguments,
        run=create_vapid_keys,
    ),
    DeveloperCommand(
        name="send_test_email",
        description=(
            "Check the Mailjet settings with one fixed email. It asks for the "
            "recipient. Without --really-send nothing is sent."
        ),
        add_arguments=_add_send_test_email_arguments,
        run=send_test_email,
    ),
    DeveloperCommand(
        name="create_missing_stripe_prices",
        description=(
            "Create the missing products and prices of the paid plans in Stripe "
            "now. The worker also does it every hour."
        ),
        add_arguments=_add_create_missing_stripe_prices_arguments,
        run=run_create_missing_stripe_prices,
    ),
    DeveloperCommand(
        name="run_mcp_server_local",
        description=(
            "Serve one local MCP client over standard input and output. The client "
            "starts it. Only for development: it refuses to start in production."
        ),
        add_arguments=_add_no_arguments,
        run=run_mcp_server_local,
    ),
)


def build_argument_parser(
    commands: Sequence[DeveloperCommand],
) -> argparse.ArgumentParser:
    """Build the parser with one sub-command per developer command.

    Args:
        commands: The commands that can be run.

    Returns:
        A parser. After parsing, `command_name` holds the chosen name, or None
        when no name was given.
    """
    # The main parser. With no commands yet, the list says so clearly.
    command_list_text = (
        "Available commands are listed below." if commands else "No commands yet."
    )
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description=f"Developer commands of the backend. {command_list_text}",
    )

    # One sub-parser per command. argparse shows them in the help text and
    # refuses unknown names with a list of the valid ones.
    subparsers = parser.add_subparsers(
        dest="command_name", title="commands", metavar="<command>"
    )
    for command in commands:
        command_parser = subparsers.add_parser(
            command.name, help=command.description, description=command.description
        )
        command.add_arguments(command_parser)

    return parser


def main(
    arguments: Sequence[str] | None = None,
    commands: Sequence[DeveloperCommand] = DEVELOPER_COMMANDS,
) -> int:
    """Read the command line and run the chosen command.

    Args:
        arguments: The words after the program name. None reads them from
            `sys.argv` (the normal way). Tests pass their own list.
        commands: The commands that can be run. Tests pass their own.

    Returns:
        The exit code: 0 for success. An unknown command or a wrong option
        stops the program with exit code 2 (argparse does this).
    """
    parser = build_argument_parser(commands)
    parsed_arguments = parser.parse_args(arguments)

    # No command name: show the list of commands and the help.
    if parsed_arguments.command_name is None:
        parser.print_help()
        return 0

    # Run the chosen command. argparse has already checked that it exists.
    commands_by_name = {command.name: command for command in commands}
    chosen_command = commands_by_name[parsed_arguments.command_name]
    return chosen_command.run(parsed_arguments)


# Runs only with `python -m app.command_line`, not when another file imports it.
if __name__ == "__main__":
    sys.exit(main())
