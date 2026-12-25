/**
 * Unit tests for what the pages show for a subscription (SCREENS S-09,
 * S-15; PRD B-07 to B-09).
 */
import { describe, expect, it } from "vitest";

import {
  formatPriceAmount,
  getPaymentMethodTextKey,
  getPeriodDateLabelKey,
  getProfileCompletedMessage,
  getReadOnlyCause,
  getSubscriptionStatusDisplay,
  getUsageNumbers,
} from "@/features/billing/subscription-display";
import type { Subscription } from "@/features/billing/subscription-types";
import {
  buildPaidSubscription,
  buildReadOnlyOverview,
  buildSubscription,
  buildSubscriptionOverview,
} from "@/tests/support/subscription-overview";

// A value of a newer server that this version of the app does not know.
const unknownStatus = "paused" as Subscription["subscription_status"];
const unknownPaymentMethod = "crypto" as Subscription["payment_method_type"];
const canceledAt = "2026-12-20T10:00:00Z";

describe("getSubscriptionStatusDisplay and getPeriodDateLabelKey", () => {
  it.each([
    ["trial", buildSubscription(), "statusTrial", "trialEndsLabel"],
    ["active", buildPaidSubscription(), "statusActive", "renewsLabel"],
    [
      "canceled but active",
      buildPaidSubscription({ canceled_at: canceledAt }),
      "statusCanceledActive",
      "planEndsLabel",
    ],
    [
      "past_due",
      buildPaidSubscription({ subscription_status: "past_due" }),
      "statusPastDue",
      null,
    ],
    [
      "canceled",
      buildPaidSubscription({ subscription_status: "canceled" }),
      "statusCanceled",
      null,
    ],
    [
      "expired",
      buildPaidSubscription({ subscription_status: "expired" }),
      "statusExpired",
      null,
    ],
    [
      "unknown",
      buildPaidSubscription({ subscription_status: unknownStatus }),
      "statusUnknown",
      null,
    ],
  ])(
    "test_subscription_status_gives_text_and_date_label [%s]",
    (_caseName, subscription, statusTextKey, dateLabelKey) => {
      // Act and assert
      expect(getSubscriptionStatusDisplay(subscription).textKey).toBe(
        statusTextKey,
      );
      expect(getPeriodDateLabelKey(subscription)).toBe(dateLabelKey);
    },
  );
});

describe("getPaymentMethodTextKey", () => {
  it.each([
    [null, null],
    ["visa", "paymentMethodVisa"],
    ["mastercard", "paymentMethodMastercard"],
    ["paypal", "paymentMethodPaypal"],
    ["sepa_debit", "paymentMethodSepaDebit"],
    ["other", "paymentMethodOther"],
    [unknownPaymentMethod, "paymentMethodOther"],
  ] as const)(
    "test_get_payment_method_text_key_gives_name [%s]",
    (paymentMethodType, textKey) => {
      // Act and assert
      expect(getPaymentMethodTextKey(paymentMethodType)).toBe(textKey);
    },
  );
});

describe("formatPriceAmount", () => {
  it.each([
    [499, "EUR", "4,99\u00a0€"],
    [0, "EUR", "0,00\u00a0€"],
    [null, "EUR", null],
    [499, null, null],
  ])(
    "test_format_price_amount_gives_german_price [%s %s]",
    (amountInCents, currency, price) => {
      // Act and assert
      expect(formatPriceAmount(amountInCents, currency)).toBe(price);
    },
  );
});

describe("getUsageNumbers", () => {
  it.each([
    [0, 10, 10, 0],
    [3, 10, 7, 30],
    [10, 10, 0, 100],
    // After a change to a smaller plan.
    [12, 5, 0, 100],
    [0, 0, 0, 100],
  ])(
    "test_get_usage_numbers_gives_rest_and_bar [%i of %i]",
    (used, limit, remaining, filledPercent) => {
      // Act and assert
      expect(getUsageNumbers(used, limit)).toEqual({
        used,
        limit,
        remaining,
        filledPercent,
      });
    },
  );
});

describe("getReadOnlyCause", () => {
  it.each([
    ["not read-only", buildSubscriptionOverview(), null],
    [
      "past_due",
      buildReadOnlyOverview(
        buildPaidSubscription({ subscription_status: "past_due" }),
      ),
      "paymentFailed",
    ],
    ["no subscription", buildReadOnlyOverview(), "noSubscription"],
  ])(
    "test_get_read_only_cause_gives_cause [%s]",
    (_caseName, subscriptionOverview, cause) => {
      // Act and assert
      expect(getReadOnlyCause(subscriptionOverview)).toBe(cause);
    },
  );
});

describe("getProfileCompletedMessage", () => {
  it.each([
    [
      "trial",
      buildSubscriptionOverview(),
      { kind: "trialStarted", trialEnd: buildSubscription().current_period_end },
    ],
    ["no plan", buildReadOnlyOverview(), { kind: "noPlan" }],
    [
      "paid plan",
      buildSubscriptionOverview({ subscription: buildPaidSubscription() }),
      { kind: "profileOnly" },
    ],
    ["not loaded", undefined, { kind: "profileOnly" }],
  ])(
    "test_get_profile_completed_message_gives_message [%s]",
    (_caseName, subscriptionOverview, message) => {
      // Act and assert
      expect(getProfileCompletedMessage(subscriptionOverview)).toEqual(message);
    },
  );
});
