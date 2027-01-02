"""The rate limit groups of the API (SECURITY §11, API_DESIGN §1.9).

A group is one `RateLimit` with a name, a value from the settings, a window
and a rule for a Redis outage. The values come from the settings, so they can
be tuned without a code change. The windows and the rules are fixed here,
because they belong to what each group protects (SECURITY §11: "set in code
when the limit is defined").

The group `mcp` has two limits, one per minute and one per day.
"""

from dataclasses import dataclass

from app.core.config import Settings
from app.core.rate_limit import RateLimit

SECONDS_PER_MINUTE = 60
SECONDS_PER_15_MINUTES = 15 * SECONDS_PER_MINUTE
SECONDS_PER_HOUR = 60 * SECONDS_PER_MINUTE
SECONDS_PER_DAY = 24 * SECONDS_PER_HOUR

# One checkout gives about ten events. So this is enough for 60 payments in one
# minute, and Stripe sends a refused event again. It is fixed, because nobody tunes
# it for one server.
PAYMENT_WEBHOOK_REQUESTS_PER_MINUTE = 600


@dataclass(frozen=True)
class RateLimitGroups:
    """All rate limit groups of the app, built from the settings.

    Attributes:
        general_ip: Every request except `/health` and CORS preflights, per
            IP address. Fail open: an outage of Redis must not stop the whole
            API.
        general_user: Every request of a logged-in user, per user id. Fail
            open, for the same reason.
        authentication: Registration, verification code, password reset and
            reactivation, per IP address. Fail closed: this limit stops people
            who guess codes (MEMORY K-48).
        verification_code_email: Signup code checks, per email, over all IP
            addresses. Fail closed, for the same reason as authentication:
            it stops guessing the code of one email from many IP addresses
            (MEMORY D-191, K-48).
        verification_code_resend_email: Requests for a new signup code, per
            email, over all IP addresses. Fail closed: it stops sending many
            code emails to one person from many IP addresses (MEMORY D-192).
        password_reset_email: Password reset requests, per email, over all
            IP addresses. Fail closed: it stops sending many reset emails to
            one person from many IP addresses (MEMORY D-193).
        upload: Letter uploads, per user. Fail closed: Redis is also the
            broker of the background tasks (ARCHITECTURE §8), and a letter
            is read in a background task (ARCHITECTURE §1), so an upload
            could not be processed during an outage anyway. A clear `503`
            comes before any row or file is written.
        chat: Chat messages, per user. Fail closed, for the same reason as
            upload: every answer is a background task (ARCHITECTURE §1).
        export: Data export requests, per user. Fail closed, for the same
            reason as upload: an export is a background task (ARCHITECTURE
            §7.10).
        mcp_failed_check: Failed token checks of `/mcp`, per IP address, with
            the value of `authentication`. Fail closed, for the same reason. It
            has its own counter: a client with a revoked token must not lock
            other people behind its address out of the registration (MEMORY
            D-277).
        mcp_per_minute: Requests to `/mcp`, per access token. Fail closed: a
            search costs money, so nobody may search without a limit.
        mcp_per_day: The same requests per day, from 00:00 UTC. Fail closed,
            for the same reason.
        payment_webhook_ip: The events of Stripe, per IP address. They do not count
            for `general_ip`, because Stripe sends many at once. Fail open: the
            signature protects the route, and a payment must not get lost.
        payment_repair_user: How often reading the own plan can start a comparison
            with Stripe, per user. Fail closed: without Redis there is no worker
            either. The reader never sees this limit.
    """

    general_ip: RateLimit
    general_user: RateLimit
    authentication: RateLimit
    verification_code_email: RateLimit
    verification_code_resend_email: RateLimit
    password_reset_email: RateLimit
    upload: RateLimit
    chat: RateLimit
    export: RateLimit
    mcp_failed_check: RateLimit
    mcp_per_minute: RateLimit
    mcp_per_day: RateLimit
    payment_webhook_ip: RateLimit
    payment_repair_user: RateLimit


def build_rate_limit_groups(settings: Settings) -> RateLimitGroups:
    """Build the rate limit groups with the values from the settings.

    Args:
        settings: The checked app settings.

    Returns:
        The groups. Each name is unique, because it is part of the Redis key.
    """
    return RateLimitGroups(
        general_ip=RateLimit(
            name="general_ip",
            limit=settings.rate_limit_per_minute_ip,
            window_seconds=SECONDS_PER_MINUTE,
            allow_requests_when_store_unavailable=True,
        ),
        general_user=RateLimit(
            name="general_user",
            limit=settings.rate_limit_per_minute_user,
            window_seconds=SECONDS_PER_MINUTE,
            allow_requests_when_store_unavailable=True,
        ),
        authentication=RateLimit(
            name="authentication",
            limit=settings.rate_limit_authentication_per_15_minutes_ip,
            window_seconds=SECONDS_PER_15_MINUTES,
            allow_requests_when_store_unavailable=False,
        ),
        verification_code_email=RateLimit(
            name="verification_code_email",
            limit=settings.rate_limit_verification_code_per_15_minutes_email,
            window_seconds=SECONDS_PER_15_MINUTES,
            allow_requests_when_store_unavailable=False,
        ),
        verification_code_resend_email=RateLimit(
            name="verification_code_resend_email",
            limit=settings.rate_limit_verification_code_resend_per_15_minutes_email,
            window_seconds=SECONDS_PER_15_MINUTES,
            allow_requests_when_store_unavailable=False,
        ),
        password_reset_email=RateLimit(
            name="password_reset_email",
            limit=settings.rate_limit_password_reset_per_15_minutes_email,
            window_seconds=SECONDS_PER_15_MINUTES,
            allow_requests_when_store_unavailable=False,
        ),
        upload=RateLimit(
            name="upload",
            limit=settings.rate_limit_uploads_per_hour_user,
            window_seconds=SECONDS_PER_HOUR,
            allow_requests_when_store_unavailable=False,
        ),
        chat=RateLimit(
            name="chat",
            limit=settings.rate_limit_chat_per_minute_user,
            window_seconds=SECONDS_PER_MINUTE,
            allow_requests_when_store_unavailable=False,
        ),
        export=RateLimit(
            name="export",
            limit=settings.rate_limit_exports_per_day_user,
            window_seconds=SECONDS_PER_DAY,
            allow_requests_when_store_unavailable=False,
        ),
        mcp_failed_check=RateLimit(
            name="mcp_failed_check",
            limit=settings.rate_limit_authentication_per_15_minutes_ip,
            window_seconds=SECONDS_PER_15_MINUTES,
            allow_requests_when_store_unavailable=False,
        ),
        mcp_per_minute=RateLimit(
            name="mcp_per_minute",
            limit=settings.rate_limit_mcp_per_minute_token,
            window_seconds=SECONDS_PER_MINUTE,
            allow_requests_when_store_unavailable=False,
        ),
        mcp_per_day=RateLimit(
            name="mcp_per_day",
            limit=settings.rate_limit_mcp_per_day_token,
            window_seconds=SECONDS_PER_DAY,
            allow_requests_when_store_unavailable=False,
        ),
        payment_webhook_ip=RateLimit(
            name="payment_webhook_ip",
            limit=PAYMENT_WEBHOOK_REQUESTS_PER_MINUTE,
            window_seconds=SECONDS_PER_MINUTE,
            allow_requests_when_store_unavailable=True,
        ),
        payment_repair_user=RateLimit(
            name="payment_repair_user",
            limit=1,
            window_seconds=SECONDS_PER_MINUTE,
            allow_requests_when_store_unavailable=False,
        ),
    )
