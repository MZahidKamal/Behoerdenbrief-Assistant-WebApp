"""Unit tests for the middleware in `app/core/security_headers.py`."""

import allure
import pytest
from pydantic import HttpUrl
from starlette.types import Message, Receive, Scope, Send

from app.core.security_headers import SecurityHeadersMiddleware, build_origin

# Allure groups the results by feature. The headers belong to no feature.
pytestmark = [allure.feature("server")]


async def _receive_nothing() -> Message:
    return {"type": "lifespan.startup"}


async def test_security_headers_middleware_keeps_message_when_scope_is_not_http() -> (
    None
):
    # Arrange: an inner app that sends one start-up message.
    sent_messages: list[Message] = []

    async def inner_app(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "lifespan.startup.complete"})

    async def remember_message(message: Message) -> None:
        sent_messages.append(message)

    middleware = SecurityHeadersMiddleware(
        inner_app,
        documentation_enabled=True,
        frontend_base_url=HttpUrl("https://app.example.test"),
    )

    # Act
    await middleware({"type": "lifespan"}, _receive_nothing, remember_message)

    # Assert: the message is not changed and gets no headers.
    assert sent_messages == [{"type": "lifespan.startup.complete"}]


@pytest.mark.parametrize(
    ("url", "expected_origin"),
    [
        ("http://localhost:3000", "http://localhost:3000"),
        ("https://app.example.test", "https://app.example.test"),
        ("https://app.example.test:443/", "https://app.example.test"),
        ("http://app.example.test:80/", "http://app.example.test"),
        ("https://app.example.test:8443/", "https://app.example.test:8443"),
        ("https://APP.example.test/path/?a=b#c", "https://app.example.test"),
        ("https://user:secret@app.example.test/", "https://app.example.test"),
    ],
)
def test_build_origin_returns_scheme_host_and_port_when_url_has_more(
    url: str, expected_origin: str
) -> None:
    allure.dynamic.story("SECURITY §12")

    # Act and assert: a browser writes an origin without the default port.
    assert build_origin(HttpUrl(url)) == expected_origin
