"""The real adapter for emails: the Send API v3.1 of Mailjet.

One request holds one email to one person. The address of Mailjet is fixed, no
redirect is followed, no proxy of the environment is used, the whole request has
one time limit, and there is no second try in here: the caller decides about it.

The answer of Mailjet repeats the address of the recipient, and an error can
repeat other values. So a log line holds only the outcome, the HTTP status and a
checked error code (SECURITY §15).
"""

import asyncio
import base64
import json
import logging
import re
from dataclasses import replace
from typing import TYPE_CHECKING, Final

import httpx

from app.integrations.email.addresses import is_single_email_address
from app.integrations.email.base import (
    EmailMessage,
    EmailOutcome,
    EmailResult,
    check_email_message,
)
from app.integrations.retry_after import read_retry_after

if TYPE_CHECKING:
    from pydantic import SecretStr

    from app.core.config import Settings
    from app.core.date_and_time import Clock

logger = logging.getLogger(__name__)

MAILJET_SEND_URL: Final = "https://api.mailjet.com/v3.1/send"
EMAIL_SENDER_NAME: Final = "Behördenbrief Assistant"

# For the whole request, from the DNS question to the end of the answer. A large
# PDF needs some time on a slow line.
EMAIL_REQUEST_TIMEOUT_SECONDS: Final = 30.0

# A normal answer has less than 1 KB. A longer one counts as broken.
MAXIMUM_ANSWER_LENGTH: Final = 64 * 1024

# Error codes that belong to this one email: a text that is too long, an email
# that is too large, an empty value, a wrong address, too many recipients
# (dev.mailjet.com, "Send API errors", read on 2027-01-01). Every other refusal
# counts for the whole account, so a new or an unknown code is seen at once and
# no email is given up by mistake.
_ERROR_CODES_OF_ONE_EMAIL: Final = frozenset(
    {"mj-0006", "mj-0011", "mj-0012", "mj-0013", "send-0015"}
)
_ERROR_CODE_PATTERN: Final = re.compile(r"[a-z]{2,10}-[0-9]{4}")


class MailjetEmailSender:
    """Sends emails through Mailjet.

    Args:
        api_key: The public half of the login.
        api_secret: The secret half of the login.
        sender_address: The address that the reader sees. Mailjet must know it.
        clock: Tells "now" for a `Retry-After` date.
        is_sandbox: `True` only lets Mailjet check the email. Nothing is sent.
        http_transport: Only for tests: a fake transport. `None` means the real
            network.
    """

    def __init__(
        self,
        *,
        api_key: SecretStr,
        api_secret: SecretStr,
        sender_address: SecretStr,
        clock: Clock,
        is_sandbox: bool = False,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._api_secret = api_secret
        self._sender_address = sender_address
        self._clock = clock
        self._is_sandbox = is_sandbox
        self._http_transport = http_transport

    async def send_email(self, message: EmailMessage) -> EmailResult:
        """Give one email to Mailjet.

        After a time limit or a cut connection nobody knows whether the email
        went out. The result is then a temporary problem, and the next try can be
        a second email. With a `repeat_key` the email gets a campaign name of its
        own and `DeduplicateCampaign`, so Mailjet should not send a second one of
        this name to the same person. The `CustomID` of Mailjet does not do this:
        it is only a label. The page does not say what the API answers for the
        second email, and it was never tried with a real account.

        Args:
            message: The email.

        Returns:
            The result. `ACCEPTED` only when the answer says so for this email.

        Raises:
            EmailNotAllowedError: The subject, the text, the attachment or the
                repeat key breaks a rule.
        """
        # Our own mistakes are errors. They would fail for every recipient.
        check_email_message(message)

        # A broken address of one user is only a result, without a request.
        if not is_single_email_address(message.recipient_address):
            result = EmailResult(outcome=EmailOutcome.EMAIL_REFUSED)
            _log_problem(result, {"failure": "address_form"})
            return result

        body = self._build_body(message)
        try:
            # The constant is read here, at call time, so a test can lower it.
            async with asyncio.timeout(EMAIL_REQUEST_TIMEOUT_SECONDS):
                status_code, retry_after_text, answer = await self._post(body)
        except (httpx.HTTPError, TimeoutError) as error:
            result = EmailResult(outcome=EmailOutcome.TEMPORARY_PROBLEM)
            # Only the type: the error of httpx holds the whole request.
            _log_problem(result, {"error_type": type(error).__name__})
            return result

        result = _read_result(status_code, answer)
        if result.outcome == EmailOutcome.TEMPORARY_PROBLEM:
            result = replace(
                result,
                retry_after=read_retry_after(retry_after_text, self._clock.now()),
            )
        if result.outcome != EmailOutcome.ACCEPTED:
            _log_problem(result, {"status_code": status_code})
        return result

    def _build_body(self, message: EmailMessage) -> bytes:
        mailjet_message: dict[str, object] = {
            "From": {
                "Email": self._sender_address.get_secret_value(),
                "Name": EMAIL_SENDER_NAME,
            },
            "To": [{"Email": message.recipient_address}],
            "Subject": message.subject,
            "TextPart": message.text,
            # The setting of the account could be on, so each email says it.
            "TrackOpens": "disabled",
            "TrackClicks": "disabled",
        }
        if message.repeat_key is not None:
            mailjet_message["CustomCampaign"] = message.repeat_key
            mailjet_message["DeduplicateCampaign"] = True
        if message.attachment is not None:
            mailjet_message["Attachments"] = [
                {
                    "ContentType": "application/pdf",
                    "Filename": message.attachment.file_name,
                    "Base64Content": base64.b64encode(
                        message.attachment.content
                    ).decode("ascii"),
                }
            ]
        return json.dumps(
            {"Messages": [mailjet_message], "SandboxMode": self._is_sandbox},
            # Bengali letters stay as they are, so the request stays small.
            ensure_ascii=False,
        ).encode("utf-8")

    async def _post(self, body: bytes) -> tuple[int, str, bytes | None]:
        async with (
            httpx.AsyncClient(
                transport=self._http_transport,
                timeout=EMAIL_REQUEST_TIMEOUT_SECONDS,
                auth=httpx.BasicAuth(
                    self._api_key.get_secret_value(),
                    self._api_secret.get_secret_value(),
                ),
                # A proxy would see the host, and `.netrc` could give another
                # login.
                trust_env=False,
                follow_redirects=False,
            ) as client,
            client.stream(
                "POST",
                MAILJET_SEND_URL,
                headers={
                    "Content-Type": "application/json",
                    # A packed answer could grow without an end.
                    "Accept-Encoding": "identity",
                },
                content=body,
            ) as response,
        ):
            return (
                response.status_code,
                response.headers.get("Retry-After", ""),
                await _read_limited_answer(response),
            )


def create_email_sender(
    settings: Settings, clock: Clock, *, is_sandbox: bool = False
) -> MailjetEmailSender | None:
    """Build the sender from the settings. It makes no call.

    Args:
        settings: The app settings.
        clock: The clock of the worker or of the command.
        is_sandbox: `True` only lets Mailjet check the emails.

    Returns:
        The sender, or `None` when email is off because nothing is set.
    """
    api_key = settings.mailjet_api_key
    api_secret = settings.mailjet_api_secret
    sender_address = settings.email_sender_address
    # The settings allow only all three or none.
    if api_key is None or api_secret is None or sender_address is None:
        return None
    return MailjetEmailSender(
        api_key=api_key,
        api_secret=api_secret,
        sender_address=sender_address,
        clock=clock,
        is_sandbox=is_sandbox,
    )


def warn_when_email_is_off(settings: Settings) -> None:
    """Write one log line when production runs without email.

    Args:
        settings: The settings of the app.
    """
    if settings.app_env == "production" and settings.mailjet_api_key is None:
        logger.warning("Email is off, because the Mailjet settings are not set")


async def _read_limited_answer(response: httpx.Response) -> bytes | None:
    # `None` for an answer that is too long.
    answer = b""
    async for part in response.aiter_bytes():
        answer += part
        if len(answer) > MAXIMUM_ANSWER_LENGTH:
            return None
    return answer


def _read_result(status_code: int, answer: bytes | None) -> EmailResult:
    # Everything that is not clear is a temporary problem, never "accepted".
    if (
        status_code in (httpx.codes.REQUEST_TIMEOUT, httpx.codes.TOO_MANY_REQUESTS)
        or status_code >= 500
    ):
        return EmailResult(
            outcome=EmailOutcome.TEMPORARY_PROBLEM,
            is_account_limit_reached=status_code == httpx.codes.TOO_MANY_REQUESTS,
        )

    status, errors = _read_state_of_message(answer)
    error_code = _get_first_error_code(errors)

    # Wrong key, blocked account, sender not confirmed, or an address of the API
    # that is gone. The status alone is enough, also with a broken body.
    if status_code >= 400 and status_code != httpx.codes.BAD_REQUEST:
        return EmailResult(outcome=EmailOutcome.ACCOUNT_REFUSED, error_code=error_code)

    if status_code == httpx.codes.OK and status == "success" and not errors:
        return EmailResult(outcome=EmailOutcome.ACCEPTED)
    outcome = EmailOutcome.TEMPORARY_PROBLEM
    if status == "error" and errors:
        outcome = _get_outcome_of_errors(errors)
    return EmailResult(
        outcome=outcome,
        error_code=error_code,
        is_account_limit_reached=outcome == EmailOutcome.TEMPORARY_PROBLEM
        and any(
            error.get("StatusCode") == httpx.codes.TOO_MANY_REQUESTS for error in errors
        ),
    )


def _read_state_of_message(
    answer: bytes | None,
) -> tuple[str | None, list[dict[str, object]]]:
    # The answer has one entry for each email of the request, so exactly one. An
    # error of the whole request stands alone, without `Messages`.
    try:
        content = json.loads(answer or b"")
    except ValueError, RecursionError:
        return None, []
    if not isinstance(content, dict):
        return None, []
    if "Messages" not in content:
        return ("error", [content]) if "ErrorCode" in content else (None, [])

    messages = content["Messages"]
    if (
        not isinstance(messages, list)
        or len(messages) != 1
        or not isinstance(messages[0], dict)
    ):
        return None, []
    status = messages[0].get("Status")
    errors = messages[0].get("Errors") or []
    if not isinstance(status, str) or not isinstance(errors, list):
        return None, []
    # An entry with a strange form stays, as an error that nobody can read.
    return status, [error if isinstance(error, dict) else {} for error in errors]


def _get_outcome_of_errors(errors: list[dict[str, object]]) -> EmailOutcome:
    outcomes = {_get_outcome_of_error(error) for error in errors}
    # The widest problem wins: it is also there for every other email.
    for outcome in (EmailOutcome.ACCOUNT_REFUSED, EmailOutcome.TEMPORARY_PROBLEM):
        if outcome in outcomes:
            return outcome
    return EmailOutcome.EMAIL_REFUSED


def _get_outcome_of_error(error: dict[str, object]) -> EmailOutcome:
    error_code = _get_error_code(error)
    if error_code is None:
        return EmailOutcome.TEMPORARY_PROBLEM
    status_code = error.get("StatusCode")
    if isinstance(status_code, int) and (
        status_code == httpx.codes.TOO_MANY_REQUESTS or status_code >= 500
    ):
        return EmailOutcome.TEMPORARY_PROBLEM
    if error_code not in _ERROR_CODES_OF_ONE_EMAIL:
        return EmailOutcome.ACCOUNT_REFUSED
    # The same code also exists for our own sender address.
    related_names = error.get("ErrorRelatedTo")
    if isinstance(related_names, list) and any(
        str(name).startswith("From") for name in related_names
    ):
        return EmailOutcome.ACCOUNT_REFUSED
    return EmailOutcome.EMAIL_REFUSED


def _get_first_error_code(errors: list[dict[str, object]]) -> str | None:
    return next(
        (code for code in map(_get_error_code, errors) if code is not None), None
    )


def _get_error_code(error: dict[str, object]) -> str | None:
    # Only a text with the form of a code, so no other value reaches a log line.
    error_code = error.get("ErrorCode")
    if (
        isinstance(error_code, str)
        and _ERROR_CODE_PATTERN.fullmatch(error_code) is not None
    ):
        return error_code
    return None


def _log_problem(result: EmailResult, cause: dict[str, str | int]) -> None:
    # Only these fields: never an address, the subject, the text or the answer.
    # INFO, because the caller knows how bad it is and writes the warning.
    if result.error_code is not None:
        cause = cause | {"error_code": result.error_code}
    logger.info(
        "An email was not accepted.", extra={"outcome": result.outcome.value, **cause}
    )
