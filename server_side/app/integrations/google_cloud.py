"""The connection to the AI models on Google Cloud (ARCHITECTURE §8, RAG §2).

The text provider and the embedding provider use the same three things:

1. The access: project, location and the key of the service account. Only
   places inside the EU have an address here (SECURITY §9.2).
2. A client. It keeps connections open, and a connection belongs to one event
   loop. So every loop has its own client, and `close_google_cloud_clients`
   closes it before the loop ends.
3. The meaning of an error: can the same request work a moment later?

The client never tries a request again. A hidden second try costs money, and
our own code decides about it (T-153).

Only this module and the two providers import the package of Google. An error
of that package can hold the project id, a part of a letter or the address of
the service account. So it never leaves the provider: only the text of
`describe_failure` does (RULES §7, §8).
"""

import asyncio
import json
from dataclasses import dataclass, field
from typing import Final
from weakref import WeakKeyDictionary

import httpx
from google import genai
from google.auth import exceptions as google_auth_exceptions
from google.auth.credentials import Credentials
from google.genai import errors, types
from google.oauth2 import service_account
from pydantic import SecretStr

from app.core.config import InvalidSettingsError, Settings

SIGN_IN_SCOPE: Final = "https://www.googleapis.com/auth/cloud-platform"

# "Too slow" and "too many requests". Every 5xx status is temporary too.
TEMPORARY_HTTP_STATUS_CODES: Final = frozenset({408, 429})

# Too slow (408, 504) or ended by us (499). Google can charge for a long answer
# that ended this way, so nobody knows the cost (MEMORY D-346).
UNCLEAR_COST_HTTP_STATUS_CODES: Final = frozenset({408, 499, 504})


@dataclass(frozen=True, kw_only=True)
class GoogleCloudAccess:
    """What a client needs to reach the models of one location.

    Attributes:
        project_id: The project that pays for the calls.
        location: The place inside the EU where the models run.
        credentials_json: The key file of the service account.
    """

    project_id: SecretStr
    location: str
    credentials_json: SecretStr


@dataclass(frozen=True, kw_only=True)
class GoogleCloudClient:
    """The client of one event loop.

    Attributes:
        sdk_client: The client of the Google package.
        http_client: Sends its requests. It is our own, so the Google package
            has no way to try a request again or to follow a redirect.
    """

    sdk_client: genai.Client = field(repr=False)
    http_client: httpx.AsyncClient = field(repr=False)

    async def close(self) -> None:
        """Close all connections. A second call changes nothing."""
        await self.http_client.aclose()
        self.sdk_client.close()


# The key is weak: when a loop ends without the closing, its clients go too.
_clients_by_event_loop: WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[GoogleCloudAccess, GoogleCloudClient]
] = WeakKeyDictionary()


def read_google_cloud_access(
    settings: Settings, location: str | None
) -> GoogleCloudAccess:
    """Read the access from the settings and check the key.

    The settings are optional at the start of the app, because the fake
    provider does not need them. So this function checks them.

    Args:
        settings: The app settings.
        location: The place of the model: `google_cloud_location` for the text
            models, `embedding_location` for the embedding model.

    Returns:
        The access.

    Raises:
        InvalidSettingsError: A setting is missing, or the key cannot be used.
            The message names only the variables.
    """
    project_id = settings.google_cloud_project
    credentials_json = settings.google_cloud_credentials_json
    if project_id is None or location is None or credentials_json is None:
        needed_values = {
            "GOOGLE_CLOUD_PROJECT": project_id,
            # The embedding location has a default, so it is never missing.
            "GOOGLE_CLOUD_LOCATION": location,
            "GOOGLE_CLOUD_CREDENTIALS_JSON": credentials_json,
        }
        missing_names = [name for name, value in needed_values.items() if value is None]
        raise InvalidSettingsError(f"Missing settings: {', '.join(missing_names)}.")

    access = GoogleCloudAccess(
        project_id=project_id, location=location, credentials_json=credentials_json
    )
    # A broken key must stop the building, not the first letter of a user. Our
    # error is raised outside the `except`, so the first error, which can hold
    # a part of the key, is not tied to it.
    try:
        _create_credentials(access)
    except Exception:
        is_key_usable = False
    else:
        is_key_usable = True
    if not is_key_usable:
        raise InvalidSettingsError(
            "GOOGLE_CLOUD_CREDENTIALS_JSON: the private key cannot be used."
        )
    return access


def get_google_cloud_client(access: GoogleCloudAccess) -> genai.Client:
    """Give the client of the running event loop. The first call creates it.

    Args:
        access: The project, the location and the key.

    Returns:
        The client. It lives until `close_google_cloud_clients`.
    """
    clients = _clients_by_event_loop.setdefault(asyncio.get_running_loop(), {})
    if access not in clients:
        clients[access] = create_google_cloud_client(access)
    return clients[access].sdk_client


async def close_google_cloud_clients() -> None:
    """Close all clients of the running event loop.

    Whoever starts an event loop calls this before the loop ends. Without an
    open client it does nothing.
    """
    clients = _clients_by_event_loop.pop(asyncio.get_running_loop(), {})
    for client in clients.values():
        await client.close()


def create_google_cloud_client(
    access: GoogleCloudAccess,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    credentials: Credentials | None = None,
) -> GoogleCloudClient:
    """Create a client. The app uses `get_google_cloud_client`.

    Args:
        access: The project, the location and the key.
        transport: Tests give a fake one, so no request leaves the computer.
        credentials: Tests give a finished sign-in.

    Returns:
        A new client.
    """
    # No time limit here: our callers limit the whole call. `trust_env=False`:
    # no proxy from the environment gets a letter.
    http_client = httpx.AsyncClient(
        transport=transport,
        timeout=None,  # noqa: S113
        follow_redirects=False,
        trust_env=False,
    )
    sdk_client = genai.Client(
        vertexai=True,
        project=access.project_id.get_secret_value(),
        location=access.location,
        credentials=credentials or _create_credentials(access),
        http_options=types.HttpOptions(
            base_url=build_base_url(access.location),
            # The stable version. The default of the package is a test version.
            api_version="v1",
            httpx_async_client=http_client,
            # The default is one try as well. We say it, so an update of the
            # package cannot change it.
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )
    return GoogleCloudClient(sdk_client=sdk_client, http_client=http_client)


def build_base_url(location: str) -> str:
    """Build the address of a location. The address decides where a letter goes.

    Args:
        location: A location from the settings, which allow only the EU.

    Returns:
        The address, for example `https://europe-west4-aiplatform.googleapis.com/`.
    """
    if location == "eu":
        # The multi-region has an address of another form.
        return "https://aiplatform.eu.rep.googleapis.com/"
    return f"https://{location}-aiplatform.googleapis.com/"


def is_temporary_failure(error: Exception) -> bool:
    """Decide whether the same request can work a moment later.

    Args:
        error: What the Google package, the sign-in or the connection raised.

    Returns:
        True for a time limit, a broken connection, a broken answer, 408, 429
        and 5xx.
    """
    status_code = _find_status_code(error)
    if status_code is not None:
        return status_code in TEMPORARY_HTTP_STATUS_CODES or status_code >= 500
    if isinstance(error, google_auth_exceptions.GoogleAuthError):
        # The sign-in knows itself whether a wrong key or the network failed.
        return bool(error.retryable) or isinstance(
            error, google_auth_exceptions.TransportError
        )
    return isinstance(
        error,
        (
            TimeoutError,
            httpx.TransportError,
            # The status was 200, but the text was no JSON.
            errors.UnknownApiResponseError,
            json.JSONDecodeError,
        ),
    )


def is_free_failure(error: Exception) -> bool:
    """Decide whether Google surely charges nothing for the failed request.

    Google charges only for requests with the status 200:
    https://cloud.google.com/vertex-ai/generative-ai/pricing

    Args:
        error: What the Google package, the sign-in or the connection raised.

    Returns:
        True only for a received answer with 4xx or 5xx, without the unclear
        ones. A broken connection and a time limit are never surely free: the
        model can have done its work.
    """
    status_code = _find_status_code(error)
    return (
        status_code is not None
        and 400 <= status_code <= 599
        and status_code not in UNCLEAR_COST_HTTP_STATUS_CODES
    )


def describe_failure(error: Exception) -> str:
    """Describe an error without one word of the provider.

    Args:
        error: What the Google package, the sign-in or the connection raised.

    Returns:
        The HTTP status, or the name of the error class.
    """
    status_code = _find_status_code(error)
    if status_code is not None:
        return f"HTTP status {status_code}"
    return type(error).__name__


def _find_status_code(error: Exception) -> int | None:
    if isinstance(error, errors.APIError) and isinstance(error.code, int):
        return error.code
    return None


def _create_credentials(access: GoogleCloudAccess) -> Credentials:
    credentials: Credentials = service_account.Credentials.from_service_account_info(  # type: ignore[no-untyped-call]
        json.loads(access.credentials_json.get_secret_value()),
        scopes=[SIGN_IN_SCOPE],
    )
    return credentials
