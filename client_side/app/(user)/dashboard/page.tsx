/**
 * Home page `/dashboard` (SCREENS S-09; S-09 v2.2 spec.md §2): the title,
 * the message after the profile completion, the link to the profile and the
 * usage of this month. The letter cards come with later tasks.
 */
import { ArrowRight, UserRound } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { UserPage, UserPageTitle } from "@/components/ui/UserPage";
import { ProfileCompletedMessage } from "@/features/billing/components/ProfileCompletedMessage";
import { UsageCard } from "@/features/billing/components/UsageCard";
import { profilePath } from "@/features/users/user-navigation";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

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
      <UserPageTitle title={translateDashboard("title")} />

      <ProfileCompletedMessage />

      {/* The card grid: one column, two from 768px, three from 1024px. The
          links also stand in the navigation; the cards stay, because S-09 is
          approved with them. */}
      <div className="grid items-start gap-4 md:grid-cols-2 lg:grid-cols-3">
        <Link href={profilePath} className="link-card">
          {/* Decoration: the name of the link is only its text. */}
          <span aria-hidden="true" className="link-card-tile">
            <UserRound className="size-5" />
          </span>
          <span className="min-w-0 flex-1 text-h2 wrap-break-word">
            {translateDashboard("profileLink")}
          </span>
          <ArrowRight
            aria-hidden="true"
            className="link-card-arrow size-[18px]"
          />
        </Link>
        <UsageCard />
      </div>
    </UserPage>
  );
}
