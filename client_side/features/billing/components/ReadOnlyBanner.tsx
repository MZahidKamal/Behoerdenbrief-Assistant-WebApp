"use client";

/**
 * The banner of a read-only account (PRD B-09; SCREENS §2.2; UI_DESIGN
 * §9.3). Its text fits a failed payment and an account without a plan; the
 * subscription page tells which one it is.
 */
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { linkClassName } from "@/components/ui/button";
import { subscriptionPath } from "@/features/billing/subscription-types";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { completeProfilePath } from "@/features/users/login-redirect";

// No banner here: a new account has no trial before its profile is complete,
// and the subscription page has its own read-only part.
const pathsWithoutBanner: string[] = [completeProfilePath, subscriptionPath];

/**
 * The banner at the top of the user pages. It is a named region and no
 * alert, so a screen reader does not read it again on every page.
 *
 * @returns The banner, or null for a normal account and on the pages
 *   without a banner.
 */
export function ReadOnlyBanner() {
  const translateBanner = useTranslations("readOnlyBanner");
  const pathname = usePathname();
  const isReadOnly = useOwnAccount(false).data?.is_read_only === true;

  if (!isReadOnly || pathsWithoutBanner.includes(pathname)) {
    return null;
  }

  // The same space above it as above the content of a user page.
  return (
    <section
      aria-label={translateBanner("regionLabel")}
      className="pt-2 pb-6 md:pt-6 md:pb-2"
    >
      <Alert variant="info">
        <AlertTitle>{translateBanner("title")}</AlertTitle>
        <AlertDescription>
          {translateBanner("text")}{" "}
          <Link href={subscriptionPath} className={linkClassName}>
            {translateBanner("subscriptionLink")}
          </Link>
        </AlertDescription>
      </Alert>
    </section>
  );
}
