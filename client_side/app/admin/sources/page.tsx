/**
 * Admin page `/admin/sources` (SCREENS S-18): the list of knowledge sources,
 * with the forms to add and change them (PRD AD-02 to AD-05).
 */
import type { Metadata } from "next";

import { AdminKnowledgeSourcesView } from "@/features/admin/components/AdminKnowledgeSourcesView";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guards in app/admin/layout.tsx show this page only after the browser
// knows the account and the admin access, so a navigation here cannot be
// instant (MEMORY D-237, D-293).
export const instant = false;

/**
 * Page title of the knowledge sources page, in the UI language of the
 * request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("adminKnowledgeSources");
}

/**
 * The page of the knowledge sources in the admin area.
 *
 * @returns The page content.
 */
export default function AdminKnowledgeSourcesPage() {
  return <AdminKnowledgeSourcesView />;
}
