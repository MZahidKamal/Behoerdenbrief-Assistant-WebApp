"""Routes of the `billing` feature (API_DESIGN §4.8).

The app includes this router with the prefix `/api/v1`.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.date_and_time import Clock
from app.core.dependencies import CurrentUser, DatabaseSession, get_clock
from app.core.pagination import (
    PaginatedResponse,
    PaginationParameters,
    get_pagination_parameters,
)
from app.features.billing import invoice_service, overview_service, service
from app.features.billing.schemas import (
    InvoiceResponse,
    PlanListResponse,
    PlanResponse,
    SubscriptionOverviewResponse,
)

router = APIRouter(prefix="/billing", tags=["billing"])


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
