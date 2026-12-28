/**
 * What the pages show for a subscription (SCREENS S-09, S-15; PRD B-07 to
 * B-09): the status, the label of the date, the price, the payment method,
 * the usage numbers and the read-only cause. No text is here, only the keys
 * of the message group `subscription`.
 */
import type { BadgeVariant } from "@/components/ui/Badge";
import type {
  Subscription,
  SubscriptionOverview,
} from "@/features/billing/subscription-types";

/** The badge of a subscription status: its look and its text key. */
export type SubscriptionStatusDisplay = {
  /** The badge look; every one used here has an icon. */
  badgeVariant: BadgeVariant;
  /** The key of the status text. */
  textKey:
    | "statusTrial"
    | "statusActive"
    | "statusCanceledActive"
    | "statusPastDue"
    | "statusCanceled"
    | "statusExpired"
    | "statusUnknown";
};

/** The key of the label before the period date. */
export type PeriodDateLabelKey =
  | "trialEndsLabel"
  | "renewsLabel"
  | "planEndsLabel";

/** The key of the name of a payment method. */
export type PaymentMethodTextKey =
  | "paymentMethodVisa"
  | "paymentMethodMastercard"
  | "paymentMethodPaypal"
  | "paymentMethodSepaDebit"
  | "paymentMethodOther";

/** Why an account is read-only. */
export type ReadOnlyCause = "paymentFailed" | "noSubscription";

/** What the message after the profile completion says. */
export type ProfileCompletedMessageContent =
  | {
      /** The free trial runs. */
      kind: "trialStarted";
      /** The end of the trial as a time stamp of the API. */
      trialEnd: string;
    }
  | {
      /** No plan, or a plan that is not known. */
      kind: "noPlan" | "profileOnly";
    };

/** The numbers of a usage bar and of its text. */
export type UsageNumbers = {
  /** The letters used this month; can be larger than the limit. */
  used: number;
  /** The letters of one month. */
  limit: number;
  /** The letters left; never below 0. */
  remaining: number;
  /** How full the bar is, from 0 to 100. */
  filledPercent: number;
};

/**
 * Give the badge of a subscription. A canceled plan stays `active` until its
 * period ends, so it gets its own text.
 *
 * @param subscription - The subscription of the API. The admin users list
 *   knows only the status, so it gives null as the time of the cancellation.
 * @returns The look and the text key; a neutral text for a status that this
 *   version of the app does not know.
 */
export function getSubscriptionStatusDisplay(
  subscription: Pick<Subscription, "subscription_status" | "canceled_at">,
): SubscriptionStatusDisplay {
  switch (subscription.subscription_status) {
    case "trialing":
      return { badgeVariant: "info", textKey: "statusTrial" };
    case "active":
      return subscription.canceled_at === null
        ? { badgeVariant: "success", textKey: "statusActive" }
        : { badgeVariant: "info", textKey: "statusCanceledActive" };
    case "past_due":
      return { badgeVariant: "destructive", textKey: "statusPastDue" };
    case "canceled":
      return { badgeVariant: "info", textKey: "statusCanceled" };
    case "expired":
      return { badgeVariant: "info", textKey: "statusExpired" };
    default:
      // The server can be newer than this page.
      return { badgeVariant: "info", textKey: "statusUnknown" };
  }
}

/**
 * Give the label of the period date.
 *
 * @param subscription - The subscription of the API.
 * @returns The label key: a trial ends, an active plan renews, and a
 *   canceled but still active plan ends. Null when no date is shown, for
 *   example for `past_due`, because that plan does not renew by itself.
 */
export function getPeriodDateLabelKey(
  subscription: Subscription,
): PeriodDateLabelKey | null {
  switch (subscription.subscription_status) {
    case "trialing":
      return "trialEndsLabel";
    case "active":
      return subscription.canceled_at === null ? "renewsLabel" : "planEndsLabel";
    default:
      return null;
  }
}

/**
 * Give the name of a payment method.
 *
 * @param paymentMethodType - The type of the API, or null without one.
 * @returns The text key, "other" for an unknown type, or null for null.
 */
export function getPaymentMethodTextKey(
  paymentMethodType: Subscription["payment_method_type"],
): PaymentMethodTextKey | null {
  switch (paymentMethodType) {
    case null:
      return null;
    case "visa":
      return "paymentMethodVisa";
    case "mastercard":
      return "paymentMethodMastercard";
    case "paypal":
      return "paymentMethodPaypal";
    case "sepa_debit":
      return "paymentMethodSepaDebit";
    default:
      return "paymentMethodOther";
  }
}

/**
 * Write a price in the German form, for example "4,99 €", with Latin digits
 * in every UI language.
 *
 * @param amountInCents - The amount in cents, or null.
 * @param currency - The currency code, for example `EUR`, or null.
 * @returns The price text, or null when one of the two is missing.
 */
export function formatPriceAmount(
  amountInCents: number | null,
  currency: string | null,
): string | null {
  if (amountInCents === null || currency === null) {
    return null;
  }
  return new Intl.NumberFormat("de-DE", { style: "currency", currency }).format(
    amountInCents / 100,
  );
}

/**
 * Give the numbers of a usage bar. After a change to a smaller plan the used
 * number can be larger than the limit: then nothing is left, and the bar is
 * full.
 *
 * @param used - The letters used this month.
 * @param limit - The letters of one month.
 * @returns The numbers for the text and the bar.
 */
export function getUsageNumbers(used: number, limit: number): UsageNumbers {
  return {
    used,
    limit,
    remaining: Math.max(0, limit - used),
    // A limit of 0 has nothing left, so its bar is full.
    filledPercent: limit > 0 ? Math.min(100, (used / limit) * 100) : 100,
  };
}

/**
 * Choose the message after the profile completion (SCREENS S-08, S-09).
 *
 * @param subscriptionOverview - The answer of the API, or undefined when it
 *   could not be loaded.
 * @returns `trialStarted` with the end of a running trial, `noPlan` without
 *   a subscription, else `profileOnly`, which says nothing about a plan.
 */
export function getProfileCompletedMessage(
  subscriptionOverview: SubscriptionOverview | undefined,
): ProfileCompletedMessageContent {
  if (subscriptionOverview === undefined) {
    return { kind: "profileOnly" };
  }
  const { subscription } = subscriptionOverview;
  if (subscription === null) {
    return { kind: "noPlan" };
  }
  return subscription.subscription_status === "trialing"
    ? { kind: "trialStarted", trialEnd: subscription.current_period_end }
    : { kind: "profileOnly" };
}

/**
 * Tell why the account is read-only (PRD B-09).
 *
 * @param subscriptionOverview - The answer of the API.
 * @returns `paymentFailed` for a `past_due` subscription, `noSubscription`
 *   for any other read-only account, or null when it is not read-only.
 */
export function getReadOnlyCause(
  subscriptionOverview: SubscriptionOverview,
): ReadOnlyCause | null {
  if (!subscriptionOverview.is_read_only) {
    return null;
  }
  return subscriptionOverview.subscription?.subscription_status === "past_due"
    ? "paymentFailed"
    : "noSubscription";
}
