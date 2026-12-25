/**
 * Admin page `/admin/authorities` (SCREENS S-17): the list of authorities,
 * with the forms to add and edit them, and the buttons to activate and
 * deactivate them (PRD AD-01).
 */
import type { Metadata } from "next";

import { AdminAuthoritiesView } from "@/features/admin/components/AdminAuthoritiesView";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guards in app/admin/layout.tsx show this page only after the browser
// knows the account and the admin access, so a navigation here cannot be
// instant (MEMORY D-237, D-293).
export const instant = false;

/**
 * Page title of the authorities page, in the UI language of the request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("adminAuthorities");
}

/**
 * The authorities page of the admin area.
 *
 * @returns The page content.
 */
export default function AdminAuthoritiesPage() {
  return <AdminAuthoritiesView />;
}
