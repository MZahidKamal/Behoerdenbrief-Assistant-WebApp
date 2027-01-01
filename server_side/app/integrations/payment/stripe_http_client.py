"""Our own HTTP client for the package `stripe`.

The client of the package would use a proxy of the environment, wait up to 80
seconds, and send a header that describes our computer. This one sends only what
Stripe needs, only to the one address of the API, and it never follows a redirect.
"""

import asyncio
from collections.abc import Mapping
from typing import Final

import httpx
import stripe

STRIPE_API_HOST: Final = "api.stripe.com"

# For one try, from the DNS question to the end of the answer.
STRIPE_REQUEST_TIMEOUT_SECONDS: Final = 10.0

# A list of 100 checkout sessions has about 400 KB. A longer answer counts as
# broken.
MAXIMUM_ANSWER_LENGTH: Final = 2 * 1024 * 1024

# Every other header of the package stays here: it names the operating system, the
# computer and the tools that run on it.
_SENT_HEADER_NAMES: Final = frozenset(
    {"authorization", "content-type", "idempotency-key", "stripe-version"}
)


class StripeHttpClient(stripe.HTTPClient):
    """Sends the requests of the package `stripe` with `httpx`.

    The package calls only the async methods. Its other methods raise
    `NotImplementedError`, so no call can block the event loop.

    Args:
        http_transport: Only for tests: a fake transport. `None` means the real
            network.
    """

    name = "httpx"

    def __init__(self, http_transport: httpx.AsyncBaseTransport | None = None) -> None:
        super().__init__()
        self._http_transport = http_transport
        # Reading the certificates takes some time, so it happens only once and
        # not in the event loop of a request.
        self._ssl_context = httpx.create_ssl_context(trust_env=False)

    async def request_async(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        post_data: str | bytes | None = None,
    ) -> tuple[bytes, int, Mapping[str, str]]:
        """Send one request.

        Args:
            method: The HTTP method.
            url: The full address, with the query.
            headers: The headers of the package. Only some of them are sent.
            post_data: The body, already encoded.

        Returns:
            The body, the HTTP status and the headers of the answer.

        Raises:
            APIConnectionError: There is no complete answer. The text is our own.
        """
        address = httpx.URL(url)
        if (address.scheme, address.host) != ("https", STRIPE_API_HOST):
            # No value in the text: the query can hold the id of a customer.
            raise _build_error("the address is not allowed", should_retry=False)
        sent_headers = {
            name: value
            for name, value in headers.items()
            if name.lower() in _SENT_HEADER_NAMES
        }
        sent_headers["User-Agent"] = f"Stripe/v1 PythonBindings/{stripe.VERSION}"
        # A packed answer could grow without an end.
        sent_headers["Accept-Encoding"] = "identity"

        try:
            # The constant is read here, at call time, so a test can lower it.
            async with (
                asyncio.timeout(STRIPE_REQUEST_TIMEOUT_SECONDS),
                httpx.AsyncClient(
                    transport=self._http_transport,
                    verify=self._ssl_context,
                    timeout=STRIPE_REQUEST_TIMEOUT_SECONDS,
                    trust_env=False,
                    follow_redirects=False,
                ) as client,
                client.stream(
                    method, address, headers=sent_headers, content=post_data
                ) as response,
            ):
                answer = b""
                async for part in response.aiter_bytes():
                    answer += part
                    if len(answer) > MAXIMUM_ANSWER_LENGTH:
                        raise httpx.DecodingError("the answer is too long")
                return answer, response.status_code, response.headers
        except (httpx.HTTPError, TimeoutError) as error:
            failure = type(error).__name__
        # Outside of `except`, so the error of httpx does not hang on this one: it
        # holds the whole request with the key.
        raise _build_error(failure, should_retry=True)

    async def sleep_async(self, secs: float) -> None:
        """Wait before a second try.

        Args:
            secs: The seconds, chosen by the package.
        """
        await asyncio.sleep(secs)

    async def close_async(self) -> None:
        """Do nothing: every request opens and closes its own connection."""


def _build_error(text: str, *, should_retry: bool) -> stripe.APIConnectionError:
    # The class has no types in the package.
    return stripe.APIConnectionError(  # type: ignore[no-untyped-call]
        text, should_retry=should_retry
    )
