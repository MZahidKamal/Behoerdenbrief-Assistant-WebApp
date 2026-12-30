"""Unit tests: does the API know if this server can send push messages?"""

from typing import cast

import allure
import pytest
from fastapi import FastAPI, Request

from app.core.dependencies import AuthenticatedUser
from app.features.notifications.exceptions import WebPushUnavailableError
from app.features.notifications.push_subscription_repository import (
    NewPushSubscription,
)
from app.features.notifications.router import require_web_push

pytestmark = [allure.feature("notifications"), allure.story("MEMORY D-377")]


def _call(application: FastAPI) -> None:
    request = Request({"type": "http", "app": application})
    require_web_push(request, cast("AuthenticatedUser", None))


def test_push_is_allowed_only_when_the_server_has_the_keys() -> None:
    application = FastAPI()

    application.state.is_web_push_available = True
    _call(application)

    application.state.is_web_push_available = False
    with pytest.raises(WebPushUnavailableError):
        _call(application)


def test_an_app_that_does_not_know_it_is_a_mistake() -> None:
    with pytest.raises(RuntimeError, match="does not know if push is on"):
        _call(FastAPI())


def test_the_values_of_a_browser_are_never_printed() -> None:
    values = NewPushSubscription("address", "key", "secret", "device")

    assert repr(values) == "NewPushSubscription()"
