/**
 * Subscription page `/subscription` (SCREENS S-15): the current plan and the
 * usage of this month. A basic page (SCREENS §2.4); the plan cards, the
 * payment and the invoices come with T-311 to T-313.
 */
import { useTranslations } from "next-intl";

import { UserPage, UserPageTitle } from "@/components/ui/UserPage";
import { SubscriptionView } from "@/features/billing/components/SubscriptionView";

// The guard in app/(user)/layout.tsx shows this page only after the
// browser knows the account, so a navigation here cannot be instant
// (MEMORY D-237).
export const instant = false;

const pageTitleId = "subscription-title";

/**
 * The subscription page of a logged-in user.
 *
 * @returns The page content.
 */
export default function SubscriptionPage() {
  const translateSubscription = useTranslations("subscription");
  return (
    <UserPage>
      <UserPageTitle id={pageTitleId} title={translateSubscription("title")} />
      <SubscriptionView pageTitleId={pageTitleId} />
    </UserPage>
  );
}
