"use client";

/**
 * The home link of the site header (site-header v2.2 spec.md §3): the logo
 * and the app name are one link. It is a Client Component only for its
 * target and `aria-current`; the logo and the name stay rendered on the
 * server and come in as children.
 */
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { dashboardPath } from "@/features/users/login-redirect";
import { useAuthSession } from "@/lib/AuthSessionProvider";

// The start page, for everybody who is not known as logged in. It sends a
// logged-in user on to the dashboard, so a click before the session is
// known also ends on the right page.
const startPagePath = "/";

/** Props of {@link SiteHeaderHomeLink}. */
type SiteHeaderHomeLinkProps = {
  /** The logo mark and the app name, rendered on the server. */
  children: ReactNode;
};

/**
 * The link to the home page of the user: `/dashboard` when the session is
 * known as logged in, else `/` (also while the session loads, and while a
 * login waits for its 2FA code). The language is in a cookie and not in
 * the URL, so it uses `next/link` (MEMORY D-316).
 *
 * @param props - See {@link SiteHeaderHomeLinkProps}.
 * @returns The link around the logo and the name.
 */
export function SiteHeaderHomeLink({ children }: SiteHeaderHomeLinkProps) {
  const { status } = useAuthSession();
  const pathname = usePathname();
  const homePath = status === "authenticated" ? dashboardPath : startPagePath;

  // The link has no key: when the login state changes, only its href
  // changes, so the logo is not mounted again and does not play again.
  return (
    <Link
      href={homePath}
      aria-current={pathname === homePath ? "page" : undefined}
      className="home-link tap-target flex min-w-0 items-center gap-2 md:gap-2.5"
    >
      {children}
    </Link>
  );
}
