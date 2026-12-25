"""Save new rows in a test session, for the table tests (MEMORY D-178).

A helper lives here once, never as a private copy in a second test file.
"""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import Base, create_session_factory
from app.features.authorities.models import Authority
from app.features.billing.constants import (
    InvoiceStatus,
    PlanType,
    StripeSyncStatus,
    SubscriptionStatus,
)
from app.features.billing.models import Invoice, Plan, PlanPrice, Subscription
from app.features.knowledge.constants import IndexingStatus, KnowledgeSourceType
from app.features.knowledge.models import KnowledgeSource
from app.features.letters.constants import LetterKind, LetterProcessingStatus
from app.features.letters.models import Letter
from app.features.mcp_access.models import McpAccessToken
from app.features.transactions.models import Transaction
from app.features.users.models import User
from tests.factories.authorities import build_authority
from tests.factories.billing import (
    build_invoice,
    build_plan,
    build_plan_price,
    build_subscription,
)
from tests.factories.knowledge import build_knowledge_source
from tests.factories.letters import build_letter
from tests.factories.mcp_access_tokens import build_mcp_access_token
from tests.factories.transactions import build_transaction
from tests.factories.users import build_user


async def add_and_flush(session: AsyncSession, row: Base) -> None:
    """Add one new row to the session and send it to the database.

    Args:
        session: The session of the test.
        row: The new model object to save.
    """
    session.add(row)
    await session.flush()


async def add_new_user(session: AsyncSession) -> User:
    """Save a new user with invented data.

    Args:
        session: The session of the test.

    Returns:
        The saved user, with the values that the database set.
    """
    user = build_user()
    await add_and_flush(session, user)
    return user


async def add_new_transaction(session: AsyncSession) -> Transaction:
    """Save a new transaction of a new user with invented data.

    Args:
        session: The session of the test.

    Returns:
        The saved transaction, with the values that the database set.
    """
    user = await add_new_user(session)
    transaction = build_transaction(user.id)
    await add_and_flush(session, transaction)
    return transaction


async def add_new_mcp_access_token(session: AsyncSession) -> McpAccessToken:
    """Save a new MCP access token of a new admin with invented data.

    Args:
        session: The session of the test.

    Returns:
        The saved access token, with the values that the database set.
    """
    admin_user = await add_new_user(session)
    mcp_access_token = build_mcp_access_token(admin_user.id)
    await add_and_flush(session, mcp_access_token)
    return mcp_access_token


async def add_new_authority(session: AsyncSession) -> Authority:
    """Save a new authority with invented data.

    Args:
        session: The session of the test.

    Returns:
        The saved authority, with the values that the database set.
    """
    authority = build_authority()
    await add_and_flush(session, authority)
    return authority


async def add_new_knowledge_source(
    session: AsyncSession,
    source_type: str = KnowledgeSourceType.URL,
    indexing_status: str = IndexingStatus.PENDING,
    **column_values: object,
) -> KnowledgeSource:
    """Save a new, valid knowledge source of a new authority.

    Args:
        session: The session of the test.
        source_type: Where the text comes from.
        indexing_status: The state of the background work.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The saved source, with the values that the database set.
    """
    authority = await add_new_authority(session)
    knowledge_source = build_knowledge_source(
        authority.id, source_type, indexing_status, **column_values
    )
    await add_and_flush(session, knowledge_source)
    return knowledge_source


async def add_new_letter(
    session: AsyncSession,
    letter_kind: str = LetterKind.UPLOADED,
    processing_status: str = LetterProcessingStatus.QUEUED,
    **column_values: object,
) -> Letter:
    """Save a new, valid letter of a new user.

    Args:
        session: The session of the test.
        letter_kind: How the letter came into the app.
        processing_status: The state of the background work. A ready letter
            also gets a new authority.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The saved letter, with the values that the database set.
    """
    user = await add_new_user(session)
    if processing_status == LetterProcessingStatus.READY:
        authority = await add_new_authority(session)
        column_values = {"authority_id": authority.id} | column_values
    letter = build_letter(user.id, letter_kind, processing_status, **column_values)
    await add_and_flush(session, letter)
    return letter


async def add_new_plan(
    session: AsyncSession, plan_type: str = PlanType.PAID, **column_values: object
) -> Plan:
    """Save a new, valid plan.

    Args:
        session: The session of the test.
        plan_type: Free trial or paid plan.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The saved plan, with the values that the database set.
    """
    plan = build_plan(plan_type, **column_values)
    await add_and_flush(session, plan)
    return plan


async def add_new_plan_price(
    session: AsyncSession,
    stripe_sync_status: str = StripeSyncStatus.PENDING,
    **column_values: object,
) -> PlanPrice:
    """Save a new, valid current price of a new paid plan.

    Args:
        session: The session of the test.
        stripe_sync_status: Whether Stripe knows the price.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The saved price, with the values that the database set.
    """
    plan = await add_new_plan(session)
    plan_price = build_plan_price(plan.id, stripe_sync_status, **column_values)
    await add_and_flush(session, plan_price)
    return plan_price


async def add_new_subscription(
    session: AsyncSession,
    subscription_status: str = SubscriptionStatus.TRIALING,
    **column_values: object,
) -> Subscription:
    """Save a new, valid subscription of a new user.

    Args:
        session: The session of the test.
        subscription_status: The state. `trialing` and `expired` give a trial,
            every other one a paid subscription with a new plan and price.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The saved subscription, with the values that the database set.
    """
    user = await add_new_user(session)
    return await add_subscription_of_user(
        session, user.id, subscription_status, None, **column_values
    )


async def add_subscription_of_user(
    session: AsyncSession,
    user_id: UUID,
    subscription_status: str = SubscriptionStatus.TRIALING,
    plan_values: dict[str, object] | None = None,
    **column_values: object,
) -> Subscription:
    """Save a new, valid subscription of a saved user, with its own new plan.

    Args:
        session: The session of the test.
        user_id: The id of the user.
        subscription_status: The state. `trialing` and `expired` give a trial,
            every other one a paid subscription with a new plan and price.
        plan_values: Columns of the new plan, for example its limit.
        **column_values: Columns of the subscription to set.

    Returns:
        The saved subscription, with the values that the database set.
    """
    plan_values = plan_values or {}
    plan_price_id: UUID | None = None
    if subscription_status in {SubscriptionStatus.TRIALING, SubscriptionStatus.EXPIRED}:
        # Not active, so a test can save more than one trial.
        plan = await add_new_plan(
            session, PlanType.TRIAL, **({"is_active": False} | plan_values)
        )
    else:
        plan = await add_new_plan(session, PlanType.PAID, **plan_values)
        plan_price = build_plan_price(plan.id, StripeSyncStatus.SYNCED)
        await add_and_flush(session, plan_price)
        plan_price_id = plan_price.id
    subscription = build_subscription(
        user_id, plan.id, plan_price_id, subscription_status, **column_values
    )
    await add_and_flush(session, subscription)
    return subscription


async def add_new_invoice(
    session: AsyncSession,
    invoice_status: str = InvoiceStatus.OPEN,
    **column_values: object,
) -> Invoice:
    """Save a new, valid invoice of a new user with a paid subscription.

    Args:
        session: The session of the test.
        invoice_status: The state of the invoice.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The saved invoice, with the values that the database set.
    """
    subscription = await add_new_subscription(session, SubscriptionStatus.ACTIVE)
    invoice = build_invoice(
        subscription.user_id, subscription.id, invoice_status, **column_values
    )
    await add_and_flush(session, invoice)
    return invoice


async def count_rows(session: AsyncSession, model: type[Base]) -> int:
    """Count all rows of one table, as the session of the test sees them.

    Args:
        session: The session of the test.
        model: The model of the table.

    Returns:
        The number of rows.
    """
    count_result = await session.execute(select(func.count()).select_from(model))
    return count_result.scalar_one()


async def save_subscription_of_user(
    engine: AsyncEngine,
    user_id: UUID,
    subscription_status: str = SubscriptionStatus.TRIALING,
    plan_values: dict[str, object] | None = None,
    **column_values: object,
) -> UUID:
    """Save a subscription in its own session and commit it, for API tests.

    Args:
        engine: The engine for the TestDB.
        user_id: The id of a saved user.
        subscription_status: The state of the subscription.
        plan_values: Columns of the new plan, for example its limit.
        **column_values: Columns of the subscription, for example its end.

    Returns:
        The id of the subscription.
    """
    async with create_session_factory(engine)() as session:
        subscription = await add_subscription_of_user(
            session, user_id, subscription_status, plan_values, **column_values
        )
        subscription_id = subscription.id
        await session.commit()
    return subscription_id


async def save_and_commit_rows(engine: AsyncEngine, *rows: object) -> None:
    """Save new rows in their own session and commit them, for API tests.

    Args:
        engine: The engine for the TestDB.
        rows: The new model objects to save.
    """
    async with create_session_factory(engine)() as session:
        session.add_all(rows)
        await session.commit()
