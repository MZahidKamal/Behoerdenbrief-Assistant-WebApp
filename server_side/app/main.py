"""Create the FastAPI app: middleware, routers, the health check and the MCP server.

Start it locally with `uv run uvicorn app.main:app --reload` (ARCHITECTURE §12).
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.routing import Route

# The server must know all tables before it saves its first row. The import is
# only for this effect, so Ruff's unused-import rule is off for this line.
from app import database_models  # noqa: F401
from app.core.config import get_settings
from app.core.database import create_database_engine, create_session_factory
from app.core.date_and_time import SystemClock
from app.core.download_tokens import RedisDownloadTokenStore
from app.core.encryption import EncryptionKeys
from app.core.error_reports import (
    ErrorReportMiddleware,
    start_error_reports,
    stop_error_reports,
    warn_when_error_reports_are_off,
)
from app.core.exceptions import register_exception_handlers
from app.core.general_rate_limit_middleware import GeneralRateLimitMiddleware
from app.core.identity_data_retention import IdentityDataRetention
from app.core.letter_usage_limit import LetterUsageLimit
from app.core.logging import RequestIdMiddleware, configure_logging
from app.core.rate_limit import RateLimiter, RedisRateLimitCounterStore
from app.core.rate_limit_groups import build_rate_limit_groups
from app.core.redis_client import create_redis_client
from app.core.request_size_limit import RequestSizeLimitMiddleware
from app.core.security import (
    SupabaseAccessTokenVerifier,
    SupabaseJsonWebKeySetCache,
    build_json_web_key_set_url,
)
from app.core.security_headers import SecurityHeadersMiddleware
from app.core.upload_places import UploadPlaces
from app.features.admin.admin_router import router as admin_router
from app.features.authorities.admin_router import (
    router as authorities_admin_router,
)
from app.features.authorities.router import router as authorities_router
from app.features.billing.router import router as billing_router
from app.features.billing.subscription_page import build_subscription_page_url
from app.features.cases.router import router as cases_router
from app.features.downloads.router import router as downloads_router
from app.features.knowledge.admin_router import router as knowledge_admin_router
from app.features.letters.router import router as letters_router
from app.features.mcp_access.admin_router import router as mcp_access_admin_router
from app.features.notifications.router import router as notifications_router
from app.features.replies.router import router as replies_router
from app.features.users.router import router as users_router
from app.integrations.authentication.supabase import SupabaseAuthenticationAdapter
from app.integrations.email.mailjet import warn_when_email_is_off
from app.integrations.google_cloud import close_google_cloud_clients
from app.integrations.leaked_passwords.have_i_been_pwned import (
    HaveIBeenPwnedLeakedPasswordChecker,
)
from app.integrations.payment.stripe_payment import (
    create_payment_adapter,
    warn_when_payments_are_off,
)
from app.integrations.payment.stripe_webhook import create_payment_event_reader
from app.integrations.storage.supabase import SupabaseStorageAdapter
from app.mcp_server.browser_block import MCP_PATH, McpBrowserBlockMiddleware
from app.mcp_server.http_endpoint import McpHttpEndpoint, McpTrailingSlashEndpoint
from app.mcp_server.tool_calls import McpServerParts
from app.worker.celery_app import celery_app
from app.worker.task_sender import CeleryTaskSender

# CORS rules (SECURITY §12, MEMORY D-112). Only the methods of API_DESIGN.
# Only the headers the frontend sends: the login token, the body type and the
# key of a letter upload.
# The frontend may read `Retry-After` after `429 rate_limited` (API_DESIGN §1.9).
CORS_ALLOWED_METHODS = ("GET", "POST", "PATCH", "DELETE")
CORS_ALLOWED_HEADERS = ("Authorization", "Content-Type", "Idempotency-Key")
CORS_EXPOSED_HEADERS = ("Retry-After",)


class HealthResponse(BaseModel):
    """The answer of the health check.

    Attributes:
        status: Always `ok`. The endpoint is public, so it returns no other
            data (API_DESIGN §1.1).
    """

    status: Literal["ok"]


# The health check belongs to no feature, so it lives here (ARCHITECTURE §4.1).
health_router = APIRouter(tags=["health"])


@health_router.get("/health", operation_id="get_health")
async def get_health() -> HealthResponse:
    """Tell Docker and Render that the app is alive.

    Returns:
        Always `{"status": "ok"}`.
    """
    return HealthResponse(status="ok")


def create_app() -> FastAPI:
    """Build a new FastAPI app with all its parts.

    Later tasks add routers, middleware and error handlers here.

    Returns:
        A new app, ready for Uvicorn or for tests.

    Raises:
        InvalidSettingsError: A required setting is missing, or a setting has
            a wrong value.
    """
    # Read the settings first. If one is missing or wrong, the app stops
    # here with a clear message, before it can run in a broken state.
    settings = get_settings()

    # Set up the log format next, so every later step can already log.
    configure_logging(settings)

    # One engine for the whole app. Creating it does not connect yet, so the
    # app also starts (and tests run) when the database is not reachable.
    database_engine = create_database_engine(settings.database_url)

    # One Redis client for the whole app. Creating it does not connect either,
    # so the app also starts when Redis is not reachable (SECURITY §11).
    redis_client = create_redis_client(settings.redis_url)

    @asynccontextmanager
    async def run_mcp_server_and_close_connections(
        application: FastAPI,
    ) -> AsyncIterator[None]:
        """Run the MCP server, and close all connections when the app stops.

        Args:
            application: The app that starts.

        Yields:
            Nothing. The app runs between start and stop.
        """
        # The error reports start here and not in `create_app`, because commands
        # such as the export of the API types also build the app.
        start_error_reports(settings, part="api", clock=application.state.clock)
        warn_when_error_reports_are_off(settings)
        warn_when_email_is_off(settings)
        warn_when_payments_are_off(settings)

        # Each step runs even when the one before fails. The MCP server ends
        # first, because its calls use the connections. The error reports end
        # last, so an error of the other steps is still reported.
        try:
            async with application.state.mcp_http_endpoint.run(
                application.state.mcp_server_parts
            ):
                yield
        finally:
            try:
                await database_engine.dispose()
            finally:
                try:
                    await redis_client.aclose()
                finally:
                    try:
                        await close_google_cloud_clients()
                    finally:
                        # It waits a short time for the last reports, so it runs
                        # in a thread and never blocks the event loop.
                        await asyncio.to_thread(stop_error_reports)

    # The API documentation is a full map of all endpoints. It helps us while
    # we build, but in production it would only help an attacker, so there
    # `/docs` and `/openapi.json` do not exist and return 404 (SECURITY §12).
    is_production = settings.app_env == "production"

    # The title and summary are shown in /docs. We use only Swagger UI
    # (/docs), so the second docs page ReDoc is off everywhere (MEMORY D-109).
    application = FastAPI(
        title="Behördenbrief Assistant API",
        summary="Helps Bengali-speaking people understand and answer German letters.",
        docs_url=None if is_production else "/docs",
        openapi_url=None if is_production else "/openapi.json",
        redoc_url=None,
        lifespan=run_mcp_server_and_close_connections,
    )

    # `get_database_session` takes each request's session from this factory.
    session_factory = create_session_factory(database_engine)
    application.state.database_session_factory = session_factory

    # The MCP server at `/mcp`. It runs between start and stop of the app, and
    # reads its parts at the start, so a test can replace them before.
    application.state.mcp_http_endpoint = McpHttpEndpoint()
    application.state.mcp_server_parts = McpServerParts.from_settings(
        settings, session_factory
    )

    # One clock for the whole app: `get_clock` and the token check use the same
    # one, so a test can replace both at once (MEMORY D-125, D-177).
    clock = SystemClock()
    application.state.clock = clock

    # One rate limiter for the whole app, and the groups with their limits
    # (SECURITY §11). A route lists the group it needs as a dependency.
    application.state.rate_limiter = RateLimiter(
        RedisRateLimitCounterStore(redis_client), clock
    )
    application.state.rate_limit_groups = build_rate_limit_groups(settings)

    # How the IP address of a client becomes a counter identifier (MEMORY
    # D-181). The key is stored as plain bytes; no log or error shows it.
    application.state.trusted_proxy_count = settings.trusted_proxy_count
    application.state.rate_limit_ip_hash_key = (
        settings.rate_limit_ip_hash_key.get_secret_value()
    )

    # One token verifier for the whole app, so its key cache keeps the
    # Supabase public keys for 10 minutes (SECURITY §4.3). Creating it does
    # not fetch the keys yet; the first token check does.
    application.state.access_token_verifier = SupabaseAccessTokenVerifier(
        SupabaseJsonWebKeySetCache(
            build_json_web_key_set_url(settings.supabase_url), clock
        ),
        settings.supabase_jwt_issuer,
        clock,
    )

    # One authentication adapter for the whole app. `get_current_user` uses it
    # to end the Supabase session of an expired login (SECURITY §4.2, MEMORY
    # D-184). Creating it makes no call; every call makes its own HTTP client.
    application.state.authentication_adapter = SupabaseAuthenticationAdapter(
        str(settings.supabase_url),
        settings.supabase_publishable_key,
        settings.supabase_secret_key,
    )

    # One leaked-password checker for the whole app. The registration uses it
    # before it creates a login (SECURITY §4.1, MEMORY D-188). Creating it
    # makes no call; every check opens its own HTTP client.
    application.state.leaked_password_checker = HaveIBeenPwnedLeakedPasswordChecker()

    # One storage adapter for the whole app. Creating it makes no call; every
    # call opens its own HTTP client.
    application.state.storage_adapter = SupabaseStorageAdapter(
        str(settings.supabase_url), settings.supabase_secret_key
    )

    # One sender for the tasks of the worker. Creating it makes no call; every
    # send opens its own connection to the queue.
    application.state.background_task_sender = CeleryTaskSender(celery_app)

    # The places for letter uploads at the same time. All requests of this
    # process share them, so the memory stays limited (MEMORY K-113).
    application.state.upload_places = UploadPlaces()

    # The one-time download tokens are in the same Redis (SECURITY §7).
    application.state.download_token_store = RedisDownloadTokenStore(redis_client)

    # The keys for the two hashes and the encrypted columns (MEMORY D-121). A
    # hash key stays a `SecretBytes`, and `EncryptionKeys` never shows its keys
    # when printed, so no log or error shows a key (SECURITY §13).
    application.state.identity_hash_key = settings.identity_hash_key
    application.state.case_reference_hash_key = settings.case_reference_hash_key
    application.state.encryption_keys = EncryptionKeys.from_settings(settings)

    # How much AI work one letter may use before its chats close (MEMORY D-346).
    application.state.letter_usage_limit = LetterUsageLimit.from_settings(settings)

    # How long the identity data of a deleted account stays (MEMORY D-381).
    application.state.identity_data_retention = IdentityDataRetention.from_settings(
        settings
    )

    # Without the VAPID keys nobody can subscribe. The API never sends a push
    # message, so it needs only this answer and not the keys (MEMORY D-377).
    application.state.is_web_push_available = settings.vapid_public_key is not None

    # One adapter for the payments, or `None` when they are off. Creating it makes
    # no call. Stripe sends the user back to this address of our frontend.
    application.state.payment_adapter = create_payment_adapter(settings)
    application.state.payment_event_reader = create_payment_event_reader(settings)
    application.state.subscription_page_url = build_subscription_page_url(
        settings.frontend_base_url
    )

    # Count every request per IP address (SECURITY §11). The first middleware
    # added is the innermost one. So CORS answers a preflight before it and
    # a preflight is not counted; its `429` answer gets the CORS headers; and
    # the request id is already set, so its log lines have it.
    application.add_middleware(
        GeneralRateLimitMiddleware, frontend_base_url=settings.frontend_base_url
    )

    # Give every request its own id, so all log lines of one request can be
    # found together (RULES §8).
    application.add_middleware(RequestIdMiddleware)

    # Stop very large request bodies at `MAX_UPLOAD_REQUEST_MB`, so one
    # request cannot fill the server's memory (API_DESIGN §1.8).
    application.add_middleware(
        RequestSizeLimitMiddleware,
        max_upload_request_mb=settings.max_upload_request_mb,
    )

    # Only our frontend may read API answers in a browser (SECURITY §12).
    # No cookies are used (Bearer tokens), so no credentials. CORS is only a
    # browser rule; it never replaces the login check. It is added before the
    # security headers, so it runs inside them and its preflight answers also
    # get those headers.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=False,
        allow_methods=CORS_ALLOWED_METHODS,
        allow_headers=CORS_ALLOWED_HEADERS,
        expose_headers=CORS_EXPOSED_HEADERS,
    )

    # No browser may use the MCP server, also not our own frontend (SECURITY
    # §10a.2). It is outside CORS, because CORS would answer a preflight itself.
    application.add_middleware(
        McpBrowserBlockMiddleware, frontend_base_url=settings.frontend_base_url
    )

    # Add `Cache-Control: no-store` and the security headers to every answer
    # (SECURITY §12). Swagger UI keeps working outside production. Only our
    # frontend may put an inline download into a frame.
    application.add_middleware(
        SecurityHeadersMiddleware,
        documentation_enabled=not is_production,
        frontend_base_url=settings.frontend_base_url,
    )

    # Report every unexpected error (SECURITY §15). It is added last, so it is
    # the outermost one and also sees an error in another middleware.
    application.add_middleware(ErrorReportMiddleware)

    # Turn every error into one standard form: Problem Details (API_DESIGN §3).
    register_exception_handlers(application, settings)

    # Connect the routes. `/health` has no `/api/v1` prefix (API_DESIGN §1.1).
    application.include_router(health_router)

    # The feature routes live under `/api/v1` (API_DESIGN §1.1).
    application.include_router(users_router, prefix="/api/v1")
    application.include_router(notifications_router, prefix="/api/v1")
    application.include_router(authorities_router, prefix="/api/v1")
    application.include_router(authorities_admin_router, prefix="/api/v1/admin")
    application.include_router(knowledge_admin_router, prefix="/api/v1/admin")
    application.include_router(mcp_access_admin_router, prefix="/api/v1/admin")
    application.include_router(admin_router, prefix="/api/v1/admin")
    application.include_router(downloads_router, prefix="/api/v1")
    application.include_router(letters_router, prefix="/api/v1")
    application.include_router(cases_router, prefix="/api/v1")
    application.include_router(replies_router, prefix="/api/v1")
    application.include_router(billing_router, prefix="/api/v1")

    # The MCP server speaks its own protocol, so these are no API routes and are
    # not in `/openapi.json`. The router would redirect `/mcp/` to `/mcp`, but
    # only the exact path answers (API_DESIGN §6).
    application.router.routes.append(
        Route(MCP_PATH, application.state.mcp_http_endpoint, methods=["POST"])
    )
    application.router.routes.append(Route(f"{MCP_PATH}/", McpTrailingSlashEndpoint()))

    return application


# Uvicorn looks for this variable: `uvicorn app.main:app`.
app = create_app()
