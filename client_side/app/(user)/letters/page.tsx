/**
 * Letter history page `/letters` (SCREENS S-11): all letters of the user. A
 * basic page (SCREENS §2.4).
 */
import type { Metadata } from "next";
import { useTranslations } from "next-intl";
import { Suspense } from "react";

import { LoadingText } from "@/components/ui/LoadingText";
import { UserPage, UserPageTitle } from "@/components/ui/UserPage";
import { LetterHistoryView } from "@/features/letters/components/LetterHistoryView";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guard in app/(user)/layout.tsx shows this page only after the
// browser knows the account, so a navigation here cannot be instant
// (MEMORY D-237).
export const instant = false;

/**
 * Page title of the letter history, in the UI language of the request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("letterHistory");
}

/**
 * The letter history of a logged-in user.
 *
 * @returns The page content.
 */
export default function LettersPage() {
  const translateHistory = useTranslations("letterHistory");
  return (
    <UserPage>
      <UserPageTitle title={translateHistory("title")} />
      {/* The page number comes from the address, which the build does not
          know. */}
      <Suspense
        fallback={<LoadingText text={translateHistory("loadingText")} />}
      >
        <LetterHistoryView />
      </Suspense>
    </UserPage>
  );
}
