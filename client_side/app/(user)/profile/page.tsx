/**
 * Profile page `/profile` (SCREENS S-13; S-13 v2.3 spec.md §2): the page
 * head with the name and the email, and one sheet with the account, the
 * personal data, the security and the "My data" section. The deletion of
 * the account comes with its own task.
 */
import type { Metadata } from "next";

import { UserPage } from "@/components/ui/UserPage";
import { DataExportCard } from "@/features/profile/components/DataExportCard";
import { PersonalDataCard } from "@/features/profile/components/PersonalDataCard";
import { ProfileAccountCard } from "@/features/profile/components/ProfileAccountCard";
import { ProfilePageHead } from "@/features/profile/components/ProfilePageHead";
import { ProfileSheet } from "@/features/profile/components/ProfileSection";
import { SecurityCard } from "@/features/profile/components/SecurityCard";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guard in app/(user)/layout.tsx shows this page only after the
// browser knows the account, so a navigation here cannot be instant
// (MEMORY D-237).
export const instant = false;

/**
 * Page title of the profile page, in the UI language of the request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("profile");
}

/**
 * The profile page of a logged-in user with a complete profile.
 *
 * @returns The page content.
 */
export default function ProfilePage() {
  return (
    <UserPage>
      <ProfilePageHead />
      <ProfileSheet>
        <ProfileAccountCard />
        <PersonalDataCard />
        <SecurityCard />
        <DataExportCard />
      </ProfileSheet>
    </UserPage>
  );
}
