"use client";

/**
 * The usage card of the home page (SCREENS S-09; PRD B-02): the letters of
 * this month and the link to the subscription page. Its loading text and its
 * error stay inside the card, so the rest of the page works without it.
 */
import Link from "next/link";
import { useTranslations } from "next-intl";

import { linkClassName } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { MonthlyUsage } from "@/features/billing/components/MonthlyUsage";
import { SubscriptionLoader } from "@/features/billing/components/SubscriptionLoader";
import { subscriptionPath } from "@/features/billing/subscription-types";
import { cn } from "@/lib/class-name-merge";

const titleId = "usage-card-title";

/**
 * The card with the usage. A read-only account has no usage, so its card
 * shows only the link.
 *
 * @returns The card element.
 */
export function UsageCard() {
  const translateSubscription = useTranslations("subscription");
  return (
    <section aria-labelledby={titleId} className="min-w-0">
      <Card variant="glass">
        <CardContent className="flex flex-col items-start gap-4">
          <h2
            id={titleId}
            tabIndex={-1}
            className="text-h2 wrap-break-word text-foreground"
          >
            {translateSubscription("title")}
          </h2>
          <SubscriptionLoader titleId={titleId}>
            {({ usage }) =>
              usage !== null && (
                <div className="w-full">
                  <MonthlyUsage usage={usage} hasAuthorityList={false} />
                </div>
              )
            }
          </SubscriptionLoader>
          <Link
            href={subscriptionPath}
            className={cn(linkClassName, "tap-target text-body")}
          >
            {translateSubscription("subscriptionLink")}
          </Link>
        </CardContent>
      </Card>
    </section>
  );
}
