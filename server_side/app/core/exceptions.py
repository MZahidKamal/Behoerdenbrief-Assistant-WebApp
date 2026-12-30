"""Base class for app errors, and handlers that return Problem Details.

Every error response of the API has the same form: Problem Details
(RFC 9457, a web standard for error answers), with the media type
`application/problem+json` (API_DESIGN §3.1, MEMORY D-081).

Services never build error responses themselves. They raise a subclass of
`AppException`, and the handler here turns it into the response. Errors that
FastAPI creates by itself (validation errors, unknown routes, `HTTPException`)
get the same form.
"""

import re
from collections.abc import Mapping, Sequence
from enum import StrEnum
from http import HTTPStatus
from types import MappingProxyType
from typing import ClassVar

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, HttpUrl, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import Settings
from app.core.download_path import mask_download_token
from app.core.security_headers import SECURITY_HEADERS

# RFC 9457 gives error answers their own media type. So the frontend can see
# at once that the body is an error and not normal data.
PROBLEM_DETAILS_MEDIA_TYPE = "application/problem+json"


class CommonErrorCode(StrEnum):
    """Error codes that can happen on many endpoints (API_DESIGN §3.3).

    Features add their own codes in their `constants.py` (API_DESIGN §3.5).
    """

    MALFORMED_REQUEST = "malformed_request"
    AUTHENTICATION_REQUIRED = "authentication_required"
    INVALID_TOKEN = "invalid_token"  # noqa: S105  (an error code)
    SESSION_EXPIRED = "session_expired"
    ACCOUNT_DELETED = "account_deleted"
    PROFILE_INCOMPLETE = "profile_incomplete"
    ACCOUNT_READ_ONLY = "account_read_only"
    FORBIDDEN = "forbidden"
    MFA_REQUIRED = "mfa_required"
    ADMIN_SESSION_EXPIRED = "admin_session_expired"
    RECENT_LOGIN_REQUIRED = "recent_login_required"
    NOT_FOUND = "not_found"
    REQUEST_TIMEOUT = "request_timeout"
    INVALID_STATE = "invalid_state"
    REQUEST_TOO_LARGE = "request_too_large"
    VALIDATION_FAILED = "validation_failed"
    RATE_LIMITED = "rate_limited"
    INTERNAL_ERROR = "internal_error"
    SERVICE_UNAVAILABLE = "service_unavailable"


class FieldErrorCode(StrEnum):
    """The codes of single field errors in the `errors` list (API_DESIGN §3.3)."""

    REQUIRED = "required"
    TOO_LONG = "too_long"
    TOO_SHORT = "too_short"
    INVALID_FORMAT = "invalid_format"
    OUT_OF_RANGE = "out_of_range"
    PASSWORD_TOO_SHORT = "password_too_short"  # noqa: S105  (an error code)
    CONSENT_REQUIRED = "consent_required"
    MINIMUM_AGE_NOT_MET = "minimum_age_not_met"


# Pydantic names its errors in its own way, for example `string_too_short`.
# The frontend only knows our field codes, so we translate the common ones.
# Every other Pydantic error becomes `invalid_format`.
_FIELD_ERROR_CODES_BY_PYDANTIC_TYPE: Mapping[str, FieldErrorCode] = {
    "missing": FieldErrorCode.REQUIRED,
    "string_too_long": FieldErrorCode.TOO_LONG,
    "bytes_too_long": FieldErrorCode.TOO_LONG,
    "too_long": FieldErrorCode.TOO_LONG,
    "string_too_short": FieldErrorCode.TOO_SHORT,
    "bytes_too_short": FieldErrorCode.TOO_SHORT,
    "too_short": FieldErrorCode.TOO_SHORT,
    "greater_than": FieldErrorCode.OUT_OF_RANGE,
    "greater_than_equal": FieldErrorCode.OUT_OF_RANGE,
    "less_than": FieldErrorCode.OUT_OF_RANGE,
    "less_than_equal": FieldErrorCode.OUT_OF_RANGE,
}

# These HTTP statuses have a fixed code in API_DESIGN §3.3. Every other status
# uses its HTTP name in snake_case, for example `405 method_not_allowed`.
_DOCUMENTED_ERROR_CODES_BY_STATUS: Mapping[int, CommonErrorCode] = {
    400: CommonErrorCode.MALFORMED_REQUEST,
    401: CommonErrorCode.AUTHENTICATION_REQUIRED,
    404: CommonErrorCode.NOT_FOUND,
    413: CommonErrorCode.REQUEST_TOO_LARGE,
    429: CommonErrorCode.RATE_LIMITED,
    500: CommonErrorCode.INTERNAL_ERROR,
    503: CommonErrorCode.SERVICE_UNAVAILABLE,
}

# The answer to an unexpected error is always the same. It never says what
# went wrong inside, because that could help an attacker (SECURITY §12).
_UNEXPECTED_ERROR_DETAIL = "An unexpected error happened. Please try again later."


class AppException(Exception):
    """Base class for all expected errors of the app.

    Never raise `AppException` itself. Each feature defines subclasses in its
    `exceptions.py`, named `<Thing><Problem>Error` (RULES §2), and sets the three
    class values below. For example:

        class LetterNotFoundError(AppException):
            code = "not_found"
            status = 404
            title = "Resource not found"

    Attributes:
        code: The error code in snake_case. The frontend shows a translated
            text for it (API_DESIGN §3.3, §3.5).
        status: The HTTP status code of the response.
        title: A short English summary. It is the same every time this error
            happens.
        detail: An English text about this one case, for developers and logs.
            It must never contain personal data or letter content (RULES §7).
        headers: Fixed response headers of this kind of error, the same every
            time. Empty for most errors. An error whose headers depend on the
            case (for example `Retry-After`) overrides `get_response_headers`.
        file_position: Only for an error about one uploaded file: its position
            in the request. The first file is 0. `None` for every other error.

    Args:
        detail: Optional text about this one case. Without it, the response
            uses the title as `detail`, so the field is always there.
        file_position: The position of the uploaded file that was the cause.
    """

    code: ClassVar[str]
    status: ClassVar[int]
    title: ClassVar[str]
    # Fixed response headers of this error. Most errors have none; the login
    # errors send `WWW-Authenticate: Bearer` (API_DESIGN §3.3).
    headers: ClassVar[Mapping[str, str]] = MappingProxyType({})

    def __init__(
        self, detail: str | None = None, *, file_position: int | None = None
    ) -> None:
        self.detail = detail if detail is not None else self.title
        self.file_position = file_position
        super().__init__(self.detail)

    def get_response_headers(self) -> Mapping[str, str]:
        """Return the headers for the response of this error.

        Most errors have fixed headers, so this returns `headers`. An error
        whose headers change from case to case overrides this method.

        Returns:
            The response headers. Empty when the error has none.
        """
        return self.headers


class TemporaryError(Exception):
    """Base class for problems that can be gone a moment later.

    An integration uses it for "try again later": a timeout, a network problem,
    an outside service that is down or busy. A background task then runs its
    work again (RULES §7). Never use it when the same call would fail again,
    for example after a refused value.

    It is no `AppException`, so the API does not know it: a service turns it
    into its own API error. When failed background work has an own error code
    for the problem (API_DESIGN §3.4), the subclass sets it as the class value
    `code`, for example `llm_unavailable`.
    """


class FieldErrorResponse(BaseModel):
    """One invalid field in a `422 validation_failed` response.

    Attributes:
        pointer: Where the field is, as a JSON pointer (RFC 6901). Body fields
            point into the JSON body (`/password`, `/items/0`); other parts of
            the request start with their name (`/query/page`).
        code: The field error code. The frontend translates by this value.
        detail: English text about the problem, never the input value.
    """

    pointer: str
    code: FieldErrorCode
    detail: str


class ProblemDetailsResponse(BaseModel):
    """The body of every error response (API_DESIGN §3.1).

    Attributes:
        type: A link that names the kind of problem:
            `<FRONTEND_BASE_URL>/problems/<code>`.
        title: Short English summary of this kind of problem.
        status: The HTTP status code, the same as the response status.
        detail: English text about this one case, never personal data.
        instance: The path of the request, for example `/api/v1/letters`.
        code: The error code. The frontend translates by this value.
        errors: Only for `422 validation_failed`: the invalid fields. Other
            responses leave this field out.
        file_position: Only for an error about one uploaded file: its position
            in the request. The first file is 0. Other responses leave this
            field out.
    """

    type: str
    title: str
    status: int
    detail: str
    instance: str
    code: str
    errors: list[FieldErrorResponse] | None = None
    file_position: int | None = None

    @field_validator("instance")
    @classmethod
    def hide_download_token(cls, instance: str) -> str:
        """Hide the token of a download path, in every error answer.

        After `429 rate_limited` the token still works, and tools often keep
        the body of an error (SECURITY §15). The check is here, so no code
        that builds an error answer can forget it.

        Args:
            instance: The path of the request.

        Returns:
            The path, with `***` in place of a download token.
        """
        return mask_download_token(instance)


def build_problem_type_url(frontend_base_url: HttpUrl, code: str) -> str:
    """Build the `type` link of a problem (API_DESIGN §3.1).

    Args:
        frontend_base_url: The address of the web app, from the settings.
        code: The error code, for example `not_found`.

    Returns:
        For example `https://example.app/problems/not_found`.
    """
    # Pydantic writes a plain address with a "/" at the end. We remove it,
    # so the link never has "//" in the middle.
    return f"{str(frontend_base_url).rstrip('/')}/problems/{code}"


def build_json_pointer(location: Sequence[str | int]) -> str:
    """Turn the place of a validation error into a JSON pointer (RFC 6901).

    FastAPI gives the place as a list: first the part of the request (`body`,
    `query`, `path`, `header`, `cookie`), then the field names and list
    positions.

    Args:
        location: For example `("body", "items", 0)` or `("query", "page")`.

    Returns:
        For example `/items/0` or `/query/page`. An error about the whole body
        gives `""`, which points to the whole document.
    """
    # Body fields point into the JSON body, as in API_DESIGN §3.1. Other parts
    # keep their name in front, so `?page=0` and a body field `page` differ.
    request_part, *field_path = location
    if request_part != "body":
        field_path = [request_part, *field_path]

    # RFC 6901 writes "~" as "~0" and "/" as "~1" inside a name, so a name
    # with these signs cannot break the pointer.
    return "".join(
        "/" + str(name).replace("~", "~0").replace("/", "~1") for name in field_path
    )


def get_field_error_code(pydantic_error_type: str) -> FieldErrorCode:
    """Find our field error code for one Pydantic error.

    Args:
        pydantic_error_type: The `type` of the Pydantic error, for example
            `string_too_short`, or one of our own codes from a validator.

    Returns:
        Our code, for example `too_short`. Unknown types give `invalid_format`.
    """
    # Our own validators raise errors that already have our code as type
    # (for example `password_too_short`), so these stay as they are.
    if pydantic_error_type in FieldErrorCode:
        return FieldErrorCode(pydantic_error_type)

    return _FIELD_ERROR_CODES_BY_PYDANTIC_TYPE.get(
        pydantic_error_type, FieldErrorCode.INVALID_FORMAT
    )


def get_error_code_for_http_status(status_code: int) -> str:
    """Find the error code for an `HTTPException` with this status.

    Args:
        status_code: The HTTP status, for example `404` or `405`.

    Returns:
        The code from API_DESIGN §3.3 (for example `not_found`), or else the
        HTTP name in snake_case (for example `method_not_allowed`).
    """
    # The statuses with a fixed code in API_DESIGN §3.3.
    if status_code in _DOCUMENTED_ERROR_CODES_BY_STATUS:
        return _DOCUMENTED_ERROR_CODES_BY_STATUS[status_code]

    # Python knows the name of every standard status. "Method Not Allowed"
    # becomes "method_not_allowed".
    try:
        status_name = HTTPStatus(status_code).phrase
    except ValueError:
        # A status that is not standard. Starlette cannot create one without
        # its own detail, so this is very rare.
        if status_code >= 500:
            return CommonErrorCode.INTERNAL_ERROR
        return CommonErrorCode.MALFORMED_REQUEST
    return re.sub(r"[^a-z0-9]+", "_", status_name.lower()).strip("_")


def _get_http_status_title(status_code: int) -> str:
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return "HTTP error"


def create_problem_details_response(
    problem_details: ProblemDetailsResponse,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Turn the problem details into an HTTP response.

    Args:
        problem_details: The body of the error response.
        headers: Extra response headers, for example `Allow` after a wrong
            method.

    Returns:
        A response with the problem's status and the media type
        `application/problem+json`. Empty fields (like `errors` outside
        validation errors) are left out.
    """
    return JSONResponse(
        status_code=problem_details.status,
        content=problem_details.model_dump(mode="json", exclude_none=True),
        headers=headers,
        media_type=PROBLEM_DETAILS_MEDIA_TYPE,
    )


def create_middleware_error_response(
    error: AppException, *, request_path: str, frontend_base_url: HttpUrl
) -> JSONResponse:
    """Build the answer of a middleware that refuses a request.

    No exception handler of the app runs for an error of a middleware, so the
    middleware sends this answer itself (API_DESIGN §3.1).

    Args:
        error: Why the request is refused.
        request_path: The path of the request, without the query.
        frontend_base_url: The address of the web app, for the `type` link.

    Returns:
        The same answer that the handler gives for this error in a route.
    """
    return create_problem_details_response(
        ProblemDetailsResponse(
            type=build_problem_type_url(frontend_base_url, error.code),
            title=error.title,
            status=error.status,
            detail=error.detail,
            instance=request_path,
            code=error.code,
        ),
        headers=error.get_response_headers(),
    )


def describe_problem_answer(
    description: str, *, has_file_position: bool = False
) -> dict[str, object]:
    """Describe an error answer of a route for the API documentation.

    FastAPI would document a `model` as `application/json`. So the schema is
    written out here under the media type that the API really sends.

    Args:
        description: When this error happens, for the documentation.
        has_file_position: Whether the answer can name the position of an
            uploaded file.

    Returns:
        One entry for the `responses` of a route.
    """
    schema = ProblemDetailsResponse.model_json_schema()

    # `errors` is only in a `422 validation_failed` answer. Without it, the
    # schema needs no other schema.
    del schema["properties"]["errors"]
    del schema["$defs"]

    # The answer leaves the position out when there is none, so it is never
    # `null` as the model would say.
    del schema["properties"]["file_position"]
    if has_file_position:
        schema["properties"]["file_position"] = {
            "title": "File Position",
            "type": "integer",
            "minimum": 0,
        }
    return {
        "description": description,
        "content": {PROBLEM_DETAILS_MEDIA_TYPE: {"schema": schema}},
    }


def register_exception_handlers(application: FastAPI, settings: Settings) -> None:
    """Connect the error handlers to the app (API_DESIGN §3.2).

    Args:
        application: The FastAPI app.
        settings: The app settings. `FRONTEND_BASE_URL` is used for the `type`
            link.
    """

    # All handlers build the body in the same way. The `instance` is only
    # the path, without the query string.
    def build_problem_details(
        request: Request,
        *,
        code: str,
        status: int,
        title: str,
        detail: str,
        errors: list[FieldErrorResponse] | None = None,
        file_position: int | None = None,
    ) -> ProblemDetailsResponse:
        return ProblemDetailsResponse(
            type=build_problem_type_url(settings.frontend_base_url, code),
            title=title,
            status=status,
            detail=detail,
            instance=request.url.path,
            code=code,
            errors=errors,
            file_position=file_position,
        )

    # An expected error from a service becomes a Problem Details response.
    @application.exception_handler(AppException)
    async def handle_app_exception(
        request: Request, error: AppException
    ) -> JSONResponse:
        problem_details = build_problem_details(
            request,
            code=error.code,
            status=error.status,
            title=error.title,
            detail=error.detail,
            file_position=error.file_position,
        )
        return create_problem_details_response(
            problem_details, headers=error.get_response_headers()
        )

    # FastAPI checks every request with Pydantic. If the check fails, it
    # raises this error with one entry per problem.
    @application.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        validation_errors = error.errors()

        # A body that is not JSON at all is a broken request, not a wrong
        # field: `400 malformed_request` (API_DESIGN §3.3).
        if any(
            validation_error["type"] == "json_invalid"
            for validation_error in validation_errors
        ):
            problem_details = build_problem_details(
                request,
                code=CommonErrorCode.MALFORMED_REQUEST,
                status=400,
                title="Malformed request",
                detail="The request body is not valid JSON.",
            )
            return create_problem_details_response(problem_details)

        # Wrong fields: one entry per field. We use Pydantic's English message,
        # but never its `input`, because the input can be personal data.
        field_errors = [
            FieldErrorResponse(
                pointer=build_json_pointer(validation_error["loc"]),
                code=get_field_error_code(validation_error["type"]),
                detail=validation_error["msg"],
            )
            for validation_error in validation_errors
        ]
        problem_details = build_problem_details(
            request,
            code=CommonErrorCode.VALIDATION_FAILED,
            status=422,
            title="Request validation failed",
            detail="One or more fields are invalid.",
            errors=field_errors,
        )
        return create_problem_details_response(problem_details)

    # Starlette's `HTTPException` also covers FastAPI's `HTTPException`, and
    # the errors for unknown routes (404) and wrong methods (405).
    @application.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, error: StarletteHTTPException
    ) -> JSONResponse:
        title = _get_http_status_title(error.status_code)

        # Keep the error's own text if it is a text; else use the title.
        detail = error.detail if isinstance(error.detail, str) else title

        problem_details = build_problem_details(
            request,
            code=get_error_code_for_http_status(error.status_code),
            status=error.status_code,
            title=title,
            detail=detail,
        )

        # Keep the error's headers, for example `Allow: POST` after a wrong
        # method, or `WWW-Authenticate` after a missing login.
        return create_problem_details_response(problem_details, headers=error.headers)

    # Every other error is a bug or a broken service: `500 internal_error`
    # with a general text only (API_DESIGN §3.2). Starlette calls this handler
    # in its outermost layer and then raises the error again. So Uvicorn writes
    # the traceback to the log once; this handler does not log it a second time.
    @application.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request, error: Exception
    ) -> JSONResponse:
        problem_details = build_problem_details(
            request,
            code=CommonErrorCode.INTERNAL_ERROR,
            status=500,
            title="Internal Server Error",
            detail=_UNEXPECTED_ERROR_DETAIL,
        )

        # This answer is sent outside all middleware, so the security and
        # CORS middleware never see it. We add the same headers here
        # (SECURITY §12). Without the CORS header, the browser would hide this
        # answer, and the frontend would see only a network error (MEMORY D-112).
        response_headers = dict(SECURITY_HEADERS)
        origin = request.headers.get("origin")
        if origin is not None and origin in settings.cors_allowed_origins:
            response_headers["Access-Control-Allow-Origin"] = origin
            response_headers["Vary"] = "Origin"
        return create_problem_details_response(
            problem_details, headers=response_headers
        )
