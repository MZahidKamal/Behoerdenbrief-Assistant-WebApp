"""A Google Cloud that is not real: answers from a list, and no network.

The real package of Google builds the requests and reads the answers. Only the
last step is fake: `FakeTransport` takes the finished HTTP request.

All values are invented. The secret ones hold `SECRET_MARKER`, so one check
finds each of them in an error or in a log line.
"""

import json
import traceback
from collections import deque
from collections.abc import Iterable
from functools import cache
from typing import Final

import httpx
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from google.oauth2.credentials import Credentials
from pydantic import SecretStr

from app.integrations.google_cloud import (
    GoogleCloudAccess,
    GoogleCloudClient,
    create_google_cloud_client,
)

# An invented word, no password.
SECRET_MARKER: Final = "geheim7391"  # noqa: S105
PROJECT_ID: Final = f"project-{SECRET_MARKER}"
SERVICE_ACCOUNT_ADDRESS: Final = f"robot-{SECRET_MARKER}@example.test"
ACCESS_TOKEN: Final = f"token-{SECRET_MARKER}"
# What a provider error could repeat: a piece of the letter in the request.
LETTER_TEXT: Final = f"Sehr geehrte Frau Beispiel, {SECRET_MARKER}"


class FakeTransport(httpx.AsyncBaseTransport):
    """Gives the next answer of the list for each request.

    Attributes:
        requests: Every request in the order of the calls.
        is_closed: Whether the client has closed its connections.
    """

    def __init__(self, answers: Iterable[httpx.Response | Exception] = ()) -> None:
        self._answers = deque(answers)
        self.requests: list[httpx.Request] = []
        self.is_closed = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Record the request and give the next answer.

        Args:
            request: The finished request of the Google package.

        Returns:
            The next answer of the list.

        Raises:
            Exception: The next entry of the list is this error.
            AssertionError: The list has no entry left.
        """
        self.requests.append(request)
        if not self._answers:
            raise AssertionError(f"No answer for request {len(self.requests)}.")
        answer = self._answers.popleft()
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def aclose(self) -> None:
        """Remember that the connections were closed."""
        self.is_closed = True

    def read_sent_body(self, number: int = 0) -> dict[str, object]:
        """Read the JSON body of a request.

        Args:
            number: Which request, counted from 0.

        Returns:
            The body.
        """
        body: dict[str, object] = json.loads(self.requests[number].content)
        return body


def build_access(location: str = "eu") -> GoogleCloudAccess:
    """Build an invented access with a real, but new private key.

    Args:
        location: The place of the model.

    Returns:
        The access.
    """
    return GoogleCloudAccess(
        project_id=SecretStr(PROJECT_ID),
        location=location,
        credentials_json=SecretStr(build_credentials_text()),
    )


@cache
def build_credentials_text() -> str:
    """Build the key file of an invented service account.

    Returns:
        The JSON text. It is the same in the whole test run, because a new key
        takes a moment.
    """
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return json.dumps(
        {
            "type": "service_account",
            "private_key": private_key.private_bytes(
                Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()
            ).decode(),
            "client_email": SERVICE_ACCOUNT_ADDRESS,
            # An address of this computer where nobody listens.
            "token_uri": "https://127.0.0.1:9/token",
        }
    )


def create_fake_client(
    transport: httpx.AsyncBaseTransport, location: str = "eu"
) -> GoogleCloudClient:
    """Create a client that is already signed in and has no network.

    Args:
        transport: Gives the answers.
        location: The place of the model.

    Returns:
        The client, made by our real code.
    """
    return create_google_cloud_client(
        build_access(location),
        transport=transport,
        credentials=Credentials(token=ACCESS_TOKEN),  # type: ignore[no-untyped-call]
    )


def build_error_response(status_code: int) -> httpx.Response:
    """Build an error of the provider that repeats secret values.

    Args:
        status_code: The HTTP status.

    Returns:
        The answer.
    """
    return httpx.Response(
        status_code,
        json={
            "error": {
                "code": status_code,
                "message": f"{PROJECT_ID} {SERVICE_ACCOUNT_ADDRESS} {LETTER_TEXT}",
                "status": "INVENTED",
            }
        },
    )


def read_everything_of(error: BaseException) -> str:
    """Collect every text that an error report could show.

    Args:
        error: The error that left our code.

    Returns:
        The full traceback and all errors behind it, also the hidden ones.
    """
    texts = ["".join(traceback.format_exception(error))]
    waiting_errors: list[BaseException | None] = [error]
    while waiting_errors:
        next_error = waiting_errors.pop()
        if next_error is None:
            continue
        texts.append(f"{next_error!r} {vars(next_error)}")
        waiting_errors += [next_error.__cause__, next_error.__context__]
    return "\n".join(texts)
