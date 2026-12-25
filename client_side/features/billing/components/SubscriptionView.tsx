"use client";

/**
 * The content of the subscription page (SCREENS S-15; PRD B-07 to B-09;
 * API_DESIGN §4.8): the current plan, the usage of this month, and for a
 * read-only account what still works. A basic page (SCREENS §2.4): the plan
 * cards, the payment and the invoices come with T-311 to T-313.
 */
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Badge } from "@/components/ui/Badge";
import { Card, CardContent } from "@/components/ui/card";
import { MonthlyUsage } from "@/features/billing/components/MonthlyUsage";
import { SubscriptionLoader } from "@/features/billing/components/SubscriptionLoader";
import {
  formatPriceAmount,
  getPaymentMethodTextKey,
  getPeriodDateLabelKey,
  getReadOnlyCause,
  getSubscriptionStatusDisplay,
  type ReadOnlyCause,
} from "@/features/billing/subscription-display";
import type { Subscription } from "@/features/billing/subscription-types";
import { formatTimeStampAsGermanDate } from "@/lib/german-date";

// What a read-only account can still do, and what it cannot do (PRD B-09).
const readOnlyAllowedTextKeys = [
  "readOnlyAllowedView",
  "readOnlyAllowedPdf",
  "readOnlyAllowedDrafts",
  "readOnlyAllowedDeadlines",
  "readOnlyAllowedSettings",
] as const;
const readOnlyBlockedTextKeys = [
  "readOnlyBlockedLetters",
  "readOnlyBlockedPreview",
  "readOnlyBlockedChat",
  "readOnlyBlockedReplies",
] as const;

const readOnlyCauseTextKeys = {
  paymentFailed: "readOnlyPaymentFailedText",
  noSubscription: "readOnlyNoSubscriptionText",
} as const satisfies Record<ReadOnlyCause, string>;

/** Props of the section card. */
type SubscriptionSectionProps = {
  /** The id of the title; it also names the section. */
  titleId: string;
  /** The title text. */
  title: string;
  /** The content under the title. */
  children: ReactNode;
};

/** One card of the page with its title. */
function SubscriptionSection({
  titleId,
  title,
  children,
}: SubscriptionSectionProps) {
  return (
    <section aria-labelledby={titleId} className="min-w-0">
      <Card variant="glass">
        <CardContent className="flex flex-col gap-5">
          <h2 id={titleId} className="text-h2 wrap-break-word text-foreground">
            {title}
          </h2>
          {children}
        </CardContent>
      </Card>
    </section>
  );
}

/** One label with its value in the plan card. */
function PlanDetail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <dt className="text-small text-muted-foreground">{label}</dt>
      <dd className="text-body wrap-anywhere text-foreground">{children}</dd>
    </div>
  );
}

/** The name, kind, status, date, price and payment method of the plan. */
function PlanDetails({ subscription }: { subscription: Subscription }) {
  const translateSubscription = useTranslations("subscription");
  const statusDisplay = getSubscriptionStatusDisplay(subscription);
  const dateLabelKey = getPeriodDateLabelKey(subscription);
  const paymentMethodTextKey = getPaymentMethodTextKey(
    subscription.payment_method_type,
  );
  const price = formatPriceAmount(
    subscription.price_amount_cents,
    subscription.currency,
  );

  return (
    <dl className="grid gap-5 md:grid-cols-2">
      <PlanDetail label={translateSubscription("planNameLabel")}>
        {subscription.plan_name}
      </PlanDetail>
      <PlanDetail label={translateSubscription("planKindLabel")}>
        {translateSubscription(
          subscription.is_trial ? "planKindTrial" : "planKindPaid",
        )}
      </PlanDetail>
      <PlanDetail label={translateSubscription("statusLabel")}>
        <Badge variant={statusDisplay.badgeVariant}>
          {translateSubscription(statusDisplay.textKey)}
        </Badge>
      </PlanDetail>
      {dateLabelKey !== null && (
        <PlanDetail label={translateSubscription(dateLabelKey)}>
          {formatTimeStampAsGermanDate(subscription.current_period_end)}
        </PlanDetail>
      )}
      {price !== null && (
        <PlanDetail label={translateSubscription("priceLabel")}>
          {translateSubscription("priceText", { price })}
        </PlanDetail>
      )}
      {paymentMethodTextKey !== null && (
        <PlanDetail label={translateSubscription("paymentMethodLabel")}>
          {translateSubscription(paymentMethodTextKey)}
        </PlanDetail>
      )}
    </dl>
  );
}

/** Why the account is read-only, what still works and what does not. */
function ReadOnlyDetails({ cause }: { cause: ReadOnlyCause }) {
  const translateSubscription = useTranslations("subscription");
  const listParts = [
    { titleKey: "readOnlyAllowedTitle", textKeys: readOnlyAllowedTextKeys },
    { titleKey: "readOnlyBlockedTitle", textKeys: readOnlyBlockedTextKeys },
  ] as const;

  return (
    <>
      <p className="text-body text-foreground">
        {translateSubscription(readOnlyCauseTextKeys[cause])}
      </p>
      <div className="grid gap-5 md:grid-cols-2">
        {listParts.map(({ titleKey, textKeys }) => (
          <div key={titleKey} className="flex min-w-0 flex-col gap-2">
            <h3 className="text-h3 text-foreground">
              {translateSubscription(titleKey)}
            </h3>
            <ul className="flex list-disc flex-col gap-1 pl-5 text-body text-foreground">
              {textKeys.map((textKey) => (
                <li key={textKey}>{translateSubscription(textKey)}</li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </>
  );
}

/** Props of {@link SubscriptionView}. */
export type SubscriptionViewProps = {
  /** The id of the page title; it takes the focus after a good retry. */
  pageTitleId: string;
};

/**
 * The cards of the subscription page, or their loading text or error.
 *
 * @param props - See {@link SubscriptionViewProps}.
 * @returns The page content under the title.
 */
export function SubscriptionView({ pageTitleId }: SubscriptionViewProps) {
  const translateSubscription = useTranslations("subscription");
  return (
    <SubscriptionLoader titleId={pageTitleId}>
      {(subscriptionOverview) => {
        const { subscription, usage } = subscriptionOverview;
        const readOnlyCause = getReadOnlyCause(subscriptionOverview);
        return (
          <>
            {readOnlyCause !== null && (
              <SubscriptionSection
                titleId="subscription-read-only-title"
                title={translateSubscription("readOnlyTitle")}
              >
                <ReadOnlyDetails cause={readOnlyCause} />
              </SubscriptionSection>
            )}
            <SubscriptionSection
              titleId="subscription-plan-title"
              title={translateSubscription("planTitle")}
            >
              {subscription === null ? (
                <p className="text-body text-foreground">
                  {translateSubscription("noPlanText")}
                </p>
              ) : (
                <PlanDetails subscription={subscription} />
              )}
            </SubscriptionSection>
            {usage !== null && (
              <SubscriptionSection
                titleId="subscription-usage-title"
                title={translateSubscription("usageTitle")}
              >
                <MonthlyUsage usage={usage} hasAuthorityList />
              </SubscriptionSection>
            )}
          </>
        );
      }}
    </SubscriptionLoader>
  );
}
