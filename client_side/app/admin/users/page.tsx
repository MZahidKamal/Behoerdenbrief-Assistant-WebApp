/**
 * Admin page `/admin/users` (SCREENS S-21): the accounts with a search by
 * customer number or email (PRD AD-08).
 */
import type { Metadata } from "next";

import { AdminUsersView } from "@/features/admin/components/AdminUsersView";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guards in app/admin/layout.tsx show this page only after the browser
// knows the account and the admin access, so a navigation here cannot be
// instant (MEMORY D-237, D-293).
export const instant = false;

/**
 * Page title of the users page, in the UI language of the request. It never
 * holds the search text (SECURITY §15).
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("adminUsers");
}

/**
 * The users page of the admin area.
 *
 * @returns The page content.
 */
export default function AdminUsersPage() {
  return <AdminUsersView />;
}
