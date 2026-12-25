"""Routes of the `billing` feature (API_DESIGN §4.8).

The app includes this router with the prefix `/api/v1`.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.date_and_time import Clock
from app.core.dependencies import CurrentUser, DatabaseSession, get_clock
from app.features.billing import overview_service, service
from app.features.billing.schemas import (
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
