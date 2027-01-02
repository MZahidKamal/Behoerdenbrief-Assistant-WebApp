"""Errors of the `billing` feature (API_DESIGN §4.8)."""

from app.core.exceptions import AppException, CommonErrorCode
from app.features.billing.constants import BillingErrorCode


class SubscriptionAlreadyActiveError(AppException):
    """The user has a paid subscription, so a second one must not start.

    It is one of our rows, or one that only Stripe knows, because its message to
    us is late.
    """

    code = BillingErrorCode.SUBSCRIPTION_ALREADY_ACTIVE
    status = 409
    title = "A paid subscription exists already"


class PlanNotAvailableError(AppException):
    """Nobody can subscribe to this plan now.

    An unknown plan, a trial, a plan that is off and a price that Stripe does not
    know all give the same answer.
    """

    code = BillingErrorCode.PLAN_NOT_AVAILABLE
    status = 409
    title = "Plan not available"


class NoBillingAccountError(AppException):
    """The user never started a payment, so Stripe has no page for this user."""

    code = BillingErrorCode.NO_BILLING_ACCOUNT
    status = 409
    title = "No billing account"


class InvalidStripeSignatureError(AppException):
    """A request to the webhook is not a fresh event that Stripe signed for us.

    Every reason gives the same answer: a wrong or an old signature, a body that is
    too large or too slow, and an event of the live mode.
    """

    code = BillingErrorCode.INVALID_STRIPE_SIGNATURE
    status = 400
    title = "Invalid Stripe signature"


class PaymentsUnavailableError(AppException):
    """Payments are off, or Stripe cannot answer now."""

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"
