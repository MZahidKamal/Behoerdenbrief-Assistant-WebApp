"""Routes of the `billing` feature (API_DESIGN §4.8).

The app includes this router with the prefix `/api/v1`.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import commit_and_run_after_commit_callbacks
from app.core.date_and_time import Clock
from app.core.dependencies import (
    ActiveUser,
    AuthenticatedUser,
    CurrentUser,
    DatabaseSession,
    get_clock,
    get_database_session_factory,
)
from app.core.exceptions import describe_problem_answer
from app.core.pagination import (
    PaginatedResponse,
    PaginationParameters,
    get_pagination_parameters,
)
from app.features.billing import (
    invoice_service,
    overview_service,
    payment_page_service,
    service,
)
from app.features.billing.exceptions import PaymentsUnavailableError
from app.features.billing.payment_page_service import PayingUser
from app.features.billing.schemas import (
    CheckoutSessionRequest,
    CheckoutSessionResponse,
    InvoiceResponse,
    PlanListResponse,
    PlanResponse,
    PortalSessionResponse,
    SubscriptionOverviewResponse,
)
from app.integrations.payment.base import PaymentAdapter

router = APIRouter(prefix="/billing", tags=["billing"])

_PAYMENTS_UNAVAILABLE_ANSWER = describe_problem_answer(
    "Payments are off, or Stripe cannot answer now."
)


@router.get("/plans", operation_id="list_plans")
async def list_plans(
    _current_user: CurrentUser, database_session: DatabaseSession
) -> PlanListResponse:
    """Show the plans that can be subscribed to (API_DESIGN §4.8).

    Access: User, also with an incomplete profile or a read-only account. The
    cheapest plan is first.

    Args:
        _current_user: Only here so that the login check runs.
        database_session: The session of the request.

    Returns:
        The active paid plans with their current price.
    """
    plans = await service.list_offered_plans(database_session)
    return PlanListResponse(
        items=[
            PlanResponse.model_validate(plan, from_attributes=True) for plan in plans
        ]
    )


@router.get("/subscription", operation_id="get_subscription")
async def get_subscription(
    current_user: CurrentUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
) -> SubscriptionOverviewResponse:
    """Show the plan of the user and the usage of this month (API_DESIGN §4.8).

    Access: User, also with an incomplete profile or a read-only account. A
    read-only account has no usage. When its payment failed, the answer still
    has the subscription, so the user can repair it.

    Args:
        current_user: The user who asks.
        database_session: The session of the request.
        clock: Decides which month it is and whether a trial has ended.

    Returns:
        The plan and the usage.
    """
    overview = await overview_service.get_subscription_overview(
        database_session, current_user.user.id, clock.now()
    )
    return SubscriptionOverviewResponse.model_validate(overview, from_attributes=True)


def get_payment_adapter(request: Request, _active_user: ActiveUser) -> PaymentAdapter:
    """Return the payment adapter, or refuse the request when payments are off.

    Args:
        request: The current request; it knows its app.
        _active_user: Only for the order: without a login the answer is `401`.

    Returns:
        The adapter that `create_app` built.

    Raises:
        PaymentsUnavailableError: The server has no key of Stripe.
    """
    payment_adapter = getattr(request.app.state, "payment_adapter", None)
    if not isinstance(payment_adapter, PaymentAdapter):
        raise PaymentsUnavailableError
    return payment_adapter


def get_subscription_page_url(request: Request) -> str:
    """Return the address that Stripe sends the user back to.

    Args:
        request: The current request; it knows its app.

    Returns:
        Our subscription page. It never comes from the browser.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    subscription_page_url = getattr(request.app.state, "subscription_page_url", None)
    if not isinstance(subscription_page_url, str):
        raise RuntimeError("the app has no address of the subscription page")
    return subscription_page_url


@router.post(
    "/checkout-sessions",
    status_code=status.HTTP_201_CREATED,
    operation_id="create_checkout_session",
    responses={
        status.HTTP_409_CONFLICT: describe_problem_answer(
            "The user has a paid subscription (`subscription_already_active`), or "
            "the plan is not offered (`plan_not_available`)."
        ),
        status.HTTP_503_SERVICE_UNAVAILABLE: _PAYMENTS_UNAVAILABLE_ANSWER,
    },
)
async def create_checkout_session(
    checkout_session_request: CheckoutSessionRequest,
    active_user: ActiveUser,
    database_session: DatabaseSession,
    session_factory: Annotated[
        async_sessionmaker[AsyncSession], Depends(get_database_session_factory)
    ],
    payment_adapter: Annotated[PaymentAdapter, Depends(get_payment_adapter)],
    return_url: Annotated[str, Depends(get_subscription_page_url)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> CheckoutSessionResponse:
    """Give the link to the payment page for one plan (API_DESIGN §4.8).

    Access: Active user, also with a read-only account. The answer changes no
    subscription: only the webhook does, after the payment. An open payment page
    for the same price is used again. `409` when a paid subscription exists or
    when the plan is not offered. `503` when payments are off or Stripe cannot
    answer.

    Args:
        checkout_session_request: The chosen plan.
        active_user: The user who wants to pay.
        database_session: The session of the request.
        session_factory: Gives the short sessions of the service.
        payment_adapter: Talks to Stripe.
        return_url: Our subscription page.
        clock: Decides whether an open page has enough time left.

    Returns:
        The link for this user.
    """
    # The login check has used this session. Stripe can take seconds, and no
    # transaction may be open during that time.
    await commit_and_run_after_commit_callbacks(database_session)
    checkout_url = await payment_page_service.open_checkout_page(
        session_factory,
        payment_adapter,
        _build_paying_user(active_user),
        checkout_session_request.plan_id,
        return_url=return_url,
        clock=clock,
    )
    return CheckoutSessionResponse(checkout_url=checkout_url)


@router.post(
    "/portal-sessions",
    status_code=status.HTTP_201_CREATED,
    operation_id="create_portal_session",
    responses={
        status.HTTP_409_CONFLICT: describe_problem_answer(
            "The user never started a payment (`no_billing_account`)."
        ),
        status.HTTP_503_SERVICE_UNAVAILABLE: _PAYMENTS_UNAVAILABLE_ANSWER,
    },
)
async def create_portal_session(
    active_user: ActiveUser,
    database_session: DatabaseSession,
    payment_adapter: Annotated[PaymentAdapter, Depends(get_payment_adapter)],
    return_url: Annotated[str, Depends(get_subscription_page_url)],
) -> PortalSessionResponse:
    """Give the link to the page for the own subscription (API_DESIGN §4.8).

    Access: Active user, also with a read-only account. There the user changes
    the payment method, sees invoices or cancels. `409` when the user never
    started a payment. `503` when payments are off or Stripe cannot answer.

    Args:
        active_user: The user who asks.
        database_session: The session of the request.
        payment_adapter: Talks to Stripe.
        return_url: Our subscription page.

    Returns:
        The link for this user. It lives only for a short time.
    """
    await commit_and_run_after_commit_callbacks(database_session)
    portal_url = await payment_page_service.open_portal_page(
        payment_adapter, _build_paying_user(active_user), return_url=return_url
    )
    return PortalSessionResponse(portal_url=portal_url)


def _build_paying_user(active_user: AuthenticatedUser) -> PayingUser:
    user = active_user.user
    return PayingUser(
        user_id=user.id,
        email_address=user.email,
        stripe_customer_id=user.stripe_customer_id,
    )


@router.get("/invoices", operation_id="list_invoices")
async def list_invoices(
    current_user: CurrentUser,
    database_session: DatabaseSession,
    pagination: Annotated[PaginationParameters, Depends(get_pagination_parameters)],
) -> PaginatedResponse[InvoiceResponse]:
    """Show the invoices of the user, the newest first (API_DESIGN §4.8).

    Access: User, also with an incomplete profile or a read-only account. The
    list has every status. A draft has no number and no date yet and comes
    first.

    Args:
        current_user: The user who asks. Only invoices of this user are read.
        database_session: The session of the request.
        pagination: The page that the user wants.

    Returns:
        One page of the invoices.
    """
    invoices, total_items = await invoice_service.list_own_invoices(
        database_session, current_user.user.id, pagination
    )
    return PaginatedResponse[InvoiceResponse].create(
        items=[
            InvoiceResponse.model_validate(invoice, from_attributes=True)
            for invoice in invoices
        ],
        total_items=total_items,
        pagination=pagination,
    )
