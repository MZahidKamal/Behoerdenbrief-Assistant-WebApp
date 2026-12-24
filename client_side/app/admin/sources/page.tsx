/**
 * Admin page `/admin/sources` (SCREENS S-18): the list of knowledge sources,
 * with the forms to add and change them (PRD AD-02 to AD-05).
 */
import { AdminKnowledgeSourcesView } from "@/features/admin/components/AdminKnowledgeSourcesView";

// The guards in app/admin/layout.tsx show this page only after the browser
// knows the account and the admin access, so a navigation here cannot be
// instant (MEMORY D-237, D-293).
export const instant = false;

/**
 * The page of the knowledge sources in the admin area.
 *
 * @returns The page content.
 */
export default function AdminKnowledgeSourcesPage() {
  return <AdminKnowledgeSourcesView />;
}
