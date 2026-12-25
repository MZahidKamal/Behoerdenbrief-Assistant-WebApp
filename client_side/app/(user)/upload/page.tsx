/**
 * Upload page `/upload` (SCREENS S-10): add the files of a new letter. A
 * basic page (SCREENS §2.4).
 */
import type { Metadata } from "next";
import { useTranslations } from "next-intl";

import { UserPage, UserPageTitle } from "@/components/ui/UserPage";
import { LetterUploadView } from "@/features/letters/components/LetterUploadView";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guard in app/(user)/layout.tsx shows this page only after the
// browser knows the account, so a navigation here cannot be instant
// (MEMORY D-237).
export const instant = false;

/**
 * Page title of the upload page, in the UI language of the request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("letterUpload");
}

/**
 * The upload page of a logged-in user.
 *
 * @returns The page content.
 */
export default function UploadPage() {
  const translateUpload = useTranslations("letterUpload");
  return (
    <UserPage>
      <UserPageTitle title={translateUpload("title")} />
      <LetterUploadView />
    </UserPage>
  );
}
