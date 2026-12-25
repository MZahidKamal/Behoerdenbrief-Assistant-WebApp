/**
 * Profile completion page `/complete-profile` (SCREENS S-08): the address
 * form of a new account.
 */
import type { Metadata } from "next";

import { ProfileCompletionForm } from "@/features/profile/components/ProfileCompletionForm";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guard in app/(user)/layout.tsx shows this page only after the
// browser knows the account, so a navigation here cannot be instant
// (MEMORY D-237).
export const instant = false;

/**
 * Page title of the profile completion page, in the UI language of the
 * request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("completeProfile");
}

/**
 * The page for a verified account without a complete profile.
 *
 * @returns The page content.
 */
export default function CompleteProfilePage() {
  return <ProfileCompletionForm />;
}
