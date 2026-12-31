/**
 * Home page `/dashboard` (SCREENS S-09; S-09 v2.2 spec.md §2): the title,
 * the message after the profile completion, the links to the profile and the
 * reminder settings, the usage of this month, and the lookup of the own
 * cases. The letter cards come with later tasks.
 */
import { ArrowRight, Bell, UserRound } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { UserPage, UserPageTitle } from "@/components/ui/UserPage";
import { ProfileCompletedMessage } from "@/features/billing/components/ProfileCompletedMessage";
import { UsageCard } from "@/features/billing/components/UsageCard";
import { CaseLookupSection } from "@/features/cases/components/CaseLookupSection";
import { reminderSettingsPath } from "@/features/notifications/notification-paths";
import { profilePath } from "@/features/users/user-navigation";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

const pageTitleId = "home-page-title";

// The link cards in their order.
const linkCards = [
  { path: profilePath, messageKey: "profileLink", icon: UserRound },
  { path: reminderSettingsPath, messageKey: "remindersLink", icon: Bell },
] as const;

// The guard in app/(user)/layout.tsx shows this page only after the
// browser knows the account, so a navigation here cannot be instant
// (MEMORY D-237).
export const instant = false;

/**
 * Page title of the home page, in the UI language of the request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("dashboard");
}

/**
 * The home page of a logged-in user with a complete profile.
 *
 * @returns The page content.
 */
export default function DashboardPage() {
  const translateDashboard = useTranslations("dashboard");
  return (
    <UserPage>
      <UserPageTitle id={pageTitleId} title={translateDashboard("title")} />

      <ProfileCompletedMessage />

      {/* The card grid: one column, two from 768px, three from 1024px. The
          profile also stands in the navigation; its card stays, because S-09
          is approved with it. The reminders have only this card (MEMORY
          D-354). */}
      <div className="grid items-start gap-4 md:grid-cols-2 lg:grid-cols-3">
        {linkCards.map(({ path, messageKey, icon: CardIcon }) => (
          <Link key={path} href={path} className="link-card">
            {/* Decoration: the name of the link is only its text. */}
            <span aria-hidden="true" className="link-card-tile">
              <CardIcon className="size-5" />
            </span>
            <span className="min-w-0 flex-1 text-h2 wrap-break-word">
              {translateDashboard(messageKey)}
            </span>
            <ArrowRight
              aria-hidden="true"
              className="link-card-arrow size-[18px]"
            />
          </Link>
        ))}
        <UsageCard />
      </div>

      {/* The last part of the page: it comes in after its list has loaded,
          and nothing above it moves. */}
      <CaseLookupSection pageTitleId={pageTitleId} />
    </UserPage>
  );
}
