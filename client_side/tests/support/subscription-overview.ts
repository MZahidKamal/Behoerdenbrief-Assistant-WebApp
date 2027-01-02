/**
 * Builders for the answer of `GET /api/v1/billing/subscription` (API_DESIGN
 * §4.8), for unit, component and E2E tests. All values are invented.
 */
import type {
  Subscription,
  SubscriptionOverview,
  Usage,
} from "@/features/billing/subscription-types";

/**
 * Build a running trial; it has no price and no payment method.
 *
 * @param changes - The values that differ.
 * @returns The subscription.
 */
export function buildSubscription(
  changes: Partial<Subscription> = {},
): Subscription {
  return {
    plan_name: "Free Trial",
    is_trial: true,
    subscription_status: "trialing",
    // 00:30 on 16.01.2027 in Berlin, but still the day before in UTC.
    current_period_end: "2027-01-15T23:30:00Z",
    canceled_at: null,
    access_ends_at: null,
    payment_method_type: null,
    price_amount_cents: null,
    currency: null,
    ...changes,
  };
}

/**
 * Build a paid plan that renews.
 *
 * @param changes - The values that differ.
 * @returns The subscription.
 */
export function buildPaidSubscription(
  changes: Partial<Subscription> = {},
): Subscription {
  return buildSubscription({
    plan_name: "Basic",
    is_trial: false,
    subscription_status: "active",
    payment_method_type: "sepa_debit",
    price_amount_cents: 499,
    currency: "EUR",
    ...changes,
  });
}

/**
 * Build the usage of a month with one limit for all letters.
 *
 * @param changes - The values that differ.
 * @returns The usage.
 */
export function buildUsage(changes: Partial<Usage> = {}): Usage {
  return {
    limit_scope: "total",
    transaction_limit: 10,
    used_this_month: 3,
    remaining_this_month: 7,
    per_authority: null,
    resets_on: "2027-01-01",
    ...changes,
  };
}

/**
 * Build the whole answer: a running trial with its usage.
 *
 * @param changes - The values that differ.
 * @returns The subscription overview.
 */
export function buildSubscriptionOverview(
  changes: Partial<SubscriptionOverview> = {},
): SubscriptionOverview {
  return {
    is_read_only: false,
    subscription: buildSubscription(),
    usage: buildUsage(),
    chat_message_limit_per_letter: 20,
    ...changes,
  };
}

/**
 * Build the answer of a read-only account; it has no usage.
 *
 * @param subscription - A `past_due` subscription, or null without a plan.
 * @returns The subscription overview.
 */
export function buildReadOnlyOverview(
  subscription: Subscription | null = null,
): SubscriptionOverview {
  return buildSubscriptionOverview({
    is_read_only: true,
    subscription,
    usage: null,
    chat_message_limit_per_letter: null,
  });
}
