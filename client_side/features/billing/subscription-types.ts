/**
 * The types of the own subscription (API_DESIGN §4.8), taken from the
 * generated API types, and the path of its page.
 */
import type { components } from "@/lib/api/schema";

/** The page with the plan and the usage (SCREENS S-15). */
export const subscriptionPath = "/subscription";

/** The answer of `GET /api/v1/billing/subscription` (generated type). */
export type SubscriptionOverview =
  components["schemas"]["SubscriptionOverviewResponse"];

/** The subscription that counts now: a trial or a paid plan. */
export type Subscription = components["schemas"]["SubscriptionResponse"];

/** The letters of this month; missing for a read-only account. */
export type Usage = components["schemas"]["UsageResponse"];
