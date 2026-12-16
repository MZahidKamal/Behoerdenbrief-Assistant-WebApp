"use client";

/**
 * Sends a logged-in user from the start, login and register pages to the
 * home page (SCREENS §1.1, MEMORY D-237). It acts only when the page opened
 * while the user was already logged in: a login on the login page keeps
 * its own redirect (profile completion or `next`). It shows nothing.
 */
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { dashboardPath } from "@/features/users/login-redirect";
import {
  useAuthSession,
  type AuthSessionStatus,
} from "@/lib/AuthSessionProvider";

/**
 * Replaces the page with `/dashboard` when the first known login status
 * is `authenticated`.
 *
 * @returns Nothing; the component has no output.
 */
export function LoggedInUserRedirect(): null {
  const router = useRouter();
  const { status } = useAuthSession();
  // The first status that is not `loading`. It is set during render, once
  // (React's pattern for storing information from earlier renders).
  const [firstKnownStatus, setFirstKnownStatus] =
    useState<AuthSessionStatus>(status);
  if (firstKnownStatus === "loading" && status !== "loading") {
    setFirstKnownStatus(status);
  }

  useEffect(() => {
    if (firstKnownStatus === "authenticated") {
      router.replace(dashboardPath);
    }
  }, [firstKnownStatus, router]);

  return null;
}
