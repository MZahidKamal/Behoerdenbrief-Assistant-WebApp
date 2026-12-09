"""Count every request per IP address: the general rate limit (SECURITY §11).

The middleware runs for every HTTP request except `GET /health` (the health
check of Docker and Render must always work). CORS preflight requests never
reach it: `CORSMiddleware` is outside this middleware and answers them itself
(MEMORY D-181).

An exception handler of the app does not run for an error raised here, so the
middleware builds the `429` and `503` answers itself, in the same Problem
Details form (API_DESIGN §3.1).
"""

from pydantic import HttpUrl
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.dependencies import (
    get_client_identifier,
    get_rate_limit_groups,
    get_rate_limiter,
)
from app.core.exceptions import (
    AppException,
    ProblemDetailsResponse,
    build_problem_type_url,
    create_problem_details_response,
)

# The health check is never limited (MEMORY D-181).
HEALTH_CHECK_PATH = "/health"


class GeneralRateLimitMiddleware:
    """Refuse requests when one IP address sends too many (SECURITY §11).

    The rate limiter and the groups are not given here. They are read from
    the app at each request, like the dependencies do, so a test can replace
    them (MEMORY D-180).

    Args:
        app: The next part of the app that handles the request.
        frontend_base_url: The address of the web app, for the `type` link of
            an error answer.
    """

    def __init__(self, app: ASGIApp, frontend_base_url: HttpUrl) -> None:
        self.app = app
        self.frontend_base_url = frontend_base_url

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Count one request and refuse it when its IP address is over the limit.

        Args:
            scope: Information about the connection, for example its path.
            receive: Reads the next part of the body from the client.
            send: Sends the next message to the client.
        """
        # Only HTTP requests are counted. The health check is never limited.
        if scope["type"] != "http" or scope["path"] == HEALTH_CHECK_PATH:
            await self.app(scope, receive, send)
            return

        # The limiter and the groups live in the app state (like for routes).
        request = Request(scope)
        rate_limiter = get_rate_limiter(request)
        general_ip_limit = get_rate_limit_groups(request).general_ip

        # The identifier is a hash, so Redis never holds the IP address.
        identifier = get_client_identifier(request)
        try:
            await rate_limiter.check_rate_limit(general_ip_limit, identifier)
        except AppException as error:
            # `429 rate_limited` with `Retry-After`, or `503` when the limit
            # is closed. Build the answer here, because no error handler of
            # the app runs for a middleware.
            problem_details = ProblemDetailsResponse(
                type=build_problem_type_url(self.frontend_base_url, error.code),
                title=error.title,
                status=error.status,
                detail=error.detail,
                instance=request.url.path,
                code=error.code,
            )
            response = create_problem_details_response(
                problem_details, headers=error.get_response_headers()
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
