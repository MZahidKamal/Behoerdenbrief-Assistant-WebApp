/**
 * Admin page `/admin/billing` (SCREENS S-22): the invoices of all users with
 * a filter for the status and the period (PRD AD-09).
 */
import type { Metadata } from "next";

import { AdminBillingView } from "@/features/admin/components/AdminBillingView";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guards in app/admin/layout.tsx show this page only after the browser
// knows the account and the admin access, so a navigation here cannot be
// instant (MEMORY D-237, D-293).
export const instant = false;

/**
 * Page title of the billing page, in the UI language of the request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("adminBilling");
}

/**
 * The billing page of the admin area.
 *
 * @returns The page content.
 */
export default function AdminBillingPage() {
  return <AdminBillingView />;
}
