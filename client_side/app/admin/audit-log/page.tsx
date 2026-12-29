/**
 * Admin page `/admin/audit-log` (SCREENS S-24): what the admins did, read
 * only, with filters (PRD AD-13).
 */
import type { Metadata } from "next";

import { AdminAuditLogView } from "@/features/admin/components/AdminAuditLogView";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guards in app/admin/layout.tsx show this page only after the browser
// knows the account and the admin access, so a navigation here cannot be
// instant (MEMORY D-237, D-293).
export const instant = false;

/**
 * Page title of the audit log page, in the UI language of the request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("adminAuditLog");
}

/**
 * The audit log page of the admin area.
 *
 * @returns The page content.
 */
export default function AdminAuditLogPage() {
  return <AdminAuditLogView />;
}
