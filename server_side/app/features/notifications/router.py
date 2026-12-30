"""API routes of the `notifications` feature (API_DESIGN §4.3)."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.exceptions import RequestValidationError

from app.core.dependencies import CurrentUser, DatabaseSession
from app.core.exceptions import FieldErrorCode
from app.features.notifications import push_subscription_service
from app.features.notifications.exceptions import (
    PushAddressTakenError,
    WebPushUnavailableError,
)
from app.features.notifications.push_subscription_repository import (
    NewPushSubscription,
)
from app.features.notifications.schemas import (
    WRONG_PUSH_ADDRESS_TEXT,
    PushSubscriptionListResponse,
    PushSubscriptionRequest,
    PushSubscriptionResponse,
)

router = APIRouter(tags=["notifications"])

_SAVED_AGAIN_RESPONSE: dict[int | str, dict[str, Any]] = {
    status.HTTP_200_OK: {
        "model": PushSubscriptionResponse,
        "description": "The subscription existed and has the new values",
    }
}


def require_web_push(request: Request, _current_user: CurrentUser) -> None:
    """Refuse the request when this server cannot send push messages.

    Args:
        request: The current request; it knows its app.
        _current_user: Only for the order: without a login the answer is `401`.

    Raises:
        RuntimeError: The app was not built with `create_app`.
        WebPushUnavailableError: The server has no VAPID keys.
    """
    is_available = getattr(request.app.state, "is_web_push_available", None)
    if not isinstance(is_available, bool):
        raise RuntimeError("the app does not know if push is on")
    if not is_available:
        raise WebPushUnavailableError


@router.get("/me/push-subscriptions", operation_id="list_push_subscriptions")
async def list_push_subscriptions(
    current_user: CurrentUser, database_session: DatabaseSession
) -> PushSubscriptionListResponse:
    """List the browsers that get push messages (API_DESIGN §4.3).

    Access: User, also with a read-only account. The answer never shows the
    address or the keys of a browser.

    Args:
        current_user: The account and its checked token.
        database_session: The session of this request.

    Returns:
        At most 10 subscriptions, the newest first.
    """
    rows = await push_subscription_service.list_push_subscriptions(
        database_session, current_user.user.id
    )
    return PushSubscriptionListResponse(
        items=[
            PushSubscriptionResponse.model_validate(row, from_attributes=True)
            for row in rows
        ]
    )


@router.post(
    "/me/push-subscriptions",
    status_code=status.HTTP_201_CREATED,
    operation_id="save_push_subscription",
    responses=_SAVED_AGAIN_RESPONSE,
    dependencies=[Depends(require_web_push)],
)
async def save_push_subscription(
    push_subscription_request: PushSubscriptionRequest,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    response: Response,
) -> PushSubscriptionResponse:
    """Save the browser of the user for push messages (API_DESIGN §4.3).

    Access: User, also with a read-only account. The same browser again gives
    `200` and saves its new values. An 11th browser replaces the one that was
    saved or used longest ago. Without the keys for push on the server the
    answer is `503`.

    Args:
        push_subscription_request: The checked body.
        current_user: The account and its checked token.
        database_session: The session of this request; it commits at the end.
        response: Gets the status `200` when the browser was saved before.

    Returns:
        The subscription without its address and keys.

    Raises:
        RequestValidationError: The address cannot be used (`422`).
    """
    try:
        row, is_new = await push_subscription_service.save_push_subscription(
            database_session,
            current_user.user.id,
            NewPushSubscription(
                endpoint_url=push_subscription_request.endpoint_url,
                public_key=push_subscription_request.public_key,
                authentication_secret=push_subscription_request.authentication_secret,
                device_description=push_subscription_request.device_description,
            ),
        )
    except PushAddressTakenError:
        # Exactly the answer of `PushSubscriptionRequest` for a wrong address.
        raise RequestValidationError(
            [
                {
                    "type": FieldErrorCode.INVALID_FORMAT,
                    "loc": ("body", "endpoint_url"),
                    "msg": WRONG_PUSH_ADDRESS_TEXT,
                }
            ]
        ) from None
    if not is_new:
        response.status_code = status.HTTP_200_OK
    return PushSubscriptionResponse.model_validate(row, from_attributes=True)


@router.delete(
    "/me/push-subscriptions/{push_subscription_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_push_subscription",
)
async def delete_push_subscription(
    push_subscription_id: UUID,
    current_user: CurrentUser,
    database_session: DatabaseSession,
) -> None:
    """Turn push messages off for one browser (API_DESIGN §4.3).

    Access: User, also with a read-only account. The id of another user's
    browser gives `404`.

    Args:
        push_subscription_id: The subscription.
        current_user: The account and its checked token.
        database_session: The session of this request; it commits at the end.
    """
    await push_subscription_service.delete_push_subscription(
        database_session, current_user.user.id, push_subscription_id
    )
