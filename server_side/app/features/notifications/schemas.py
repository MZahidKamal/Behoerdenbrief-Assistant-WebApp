"""Request and response bodies of the `notifications` feature (API_DESIGN §4.3)."""

from datetime import datetime
from typing import Annotated, Final
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)
from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode
from app.core.hidden_values_model import HiddenValuesModel
from app.core.schema_validators import refuse_hidden_characters
from app.integrations.web_push.key_encoding import (
    WebPushKeyError,
    decode_authentication_secret,
    decode_public_key,
)
from app.integrations.web_push.push_service_address import (
    PushServiceAddressError,
    get_push_service_origin,
)

# The router gives the same text when the address belongs to another account. So
# nobody can see from the answer that an address is known.
WRONG_PUSH_ADDRESS_TEXT: Final = "The address must belong to a known push service."


def _require_push_service_address(address: str) -> str:
    try:
        get_push_service_origin(address)
    except PushServiceAddressError:
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, WRONG_PUSH_ADDRESS_TEXT
        ) from None
    return address


def _require_public_key(text: str) -> str:
    try:
        decode_public_key(text)
    except WebPushKeyError:
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The public key of the browser is not valid."
        ) from None
    return text


def _require_authentication_secret(text: str) -> str:
    try:
        decode_authentication_secret(text)
    except WebPushKeyError:
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The secret of the browser is not valid."
        ) from None
    return text


def _clean_device_description(text: str) -> str | None:
    # An empty text says nothing, so it is saved like a missing one.
    return refuse_hidden_characters(text) if text else None


class PushSubscriptionRequest(HiddenValuesModel):
    """The body of `POST /api/v1/me/push-subscriptions`.

    An unknown field is refused. The browser gives the first three values.

    Attributes:
        endpoint_url: The address at the push service of the browser.
        public_key: The key `p256dh` of the browser: base64url without `=`.
        authentication_secret: The key `auth` of the browser, in the same form.
        device_description: The browser and the device, at most 200 characters.
    """

    model_config = ConfigDict(extra="forbid")

    endpoint_url: Annotated[str, AfterValidator(_require_push_service_address)]
    public_key: Annotated[str, AfterValidator(_require_public_key)]
    authentication_secret: Annotated[
        str, AfterValidator(_require_authentication_secret)
    ]
    device_description: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True),
            Field(max_length=200),
            AfterValidator(_clean_device_description),
        ]
        | None
    ) = None


class PushSubscriptionResponse(BaseModel):
    """One browser of the user. It never shows the address or a key.

    Attributes:
        id: The subscription id.
        device_description: The browser and the device, or `null`.
        created_at: When the user turned push on in this browser.
    """

    id: UUID
    device_description: str | None
    created_at: datetime


class PushSubscriptionListResponse(BaseModel):
    """The browsers of the user that get push messages, the newest first.

    Attributes:
        items: At most 10 subscriptions.
    """

    items: list[PushSubscriptionResponse]
