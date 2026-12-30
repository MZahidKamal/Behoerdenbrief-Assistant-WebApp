"use client";

/**
 * Sends a logged-in user from the start, login and register pages to the
 * home page (SCREENS §1.1, MEMORY D-237). It acts only when the page opened
 * while the user was already logged in: a login on the login page keeps
 * its own redirect (profile completion or `next`). The page content shows
 * only after the browser knows that the user was not logged in.
 */
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useState, type ReactNode } from "react";

import { LoadingText } from "@/components/ui/LoadingText";
import { dashboardPath } from "@/features/users/login-redirect";
import {
  useAuthSession,
  type AuthSessionStatus,
} from "@/lib/AuthSessionProvider";

/** Props of the LoggedInUserRedirect component. */
export type LoggedInUserRedirectProps = {
  /** The page content; shown only to a user who was not logged in. */
  children?: ReactNode;
};

/**
 * Replaces the page with `/dashboard` when the first known login status
 * is `authenticated`. Until the first known status is `unauthenticated`,
 * a loading text shows instead of the page content, so a logged-in user
 * never sees the form for a moment.
 *
 * @param props - The component props.
 * @param props.children - The page content.
 * @returns The page content, or a loading text; nothing without children.
 */
export function LoggedInUserRedirect({
  children = null,
}: LoggedInUserRedirectProps) {
  const translateLoggedInUserRedirect = useTranslations("loggedInUserRedirect");
  const router = useRouter();
  const { status } = useAuthSession();
  // The first status that is not `loading`. It is set during render, once
  // (React's pattern for storing information from earlier renders).
  const [firstKnownStatus, setFirstKnownStatus] =
    useState<AuthSessionStatus>(status);
  if (firstKnownStatus === "loading" && status !== "loading") {
    setFirstKnownStatus(status);
  }

  // A stored session that could not be refreshed at first can come back
  // later. The start page then goes on, but nobody is taken away from a form
  // that they may already fill in (T-467).
  const isSessionBack =
    children === null &&
    firstKnownStatus === "session_unavailable" &&
    status === "authenticated";
  const isRedirectNeeded =
    firstKnownStatus === "authenticated" || isSessionBack;

  useEffect(() => {
    if (isRedirectNeeded) {
      router.replace(dashboardPath);
    }
  }, [isRedirectNeeded, router]);

  // Without children (the home page), the page's own content is always
  // visible, so a loading text would only flash; nothing shows.
  if (children === null) {
    return null;
  }
  // While the status loads, and while the redirect is pending, the page
  // content stays hidden. A login on the page keeps the first known
  // status `unauthenticated`, so the form stays until its own redirect.
  // A login that waits for its 2FA code also shows the page, so the login
  // page can ask for the code (MEMORY D-292).
  if (firstKnownStatus === "loading" || firstKnownStatus === "authenticated") {
    // Only the spinner and the text, centred, without the frame (S-03
    // spec.md §3.2).
    return (
      <div className="flex justify-center py-12">
        <LoadingText text={translateLoggedInUserRedirect("loadingText")} />
      </div>
    );
  }
  return children;
}
