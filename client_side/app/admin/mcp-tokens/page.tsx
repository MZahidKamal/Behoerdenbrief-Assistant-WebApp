/**
 * Admin page `/admin/mcp-tokens` (SCREENS S-23): create the tokens for the
 * MCP server, see them, and revoke them (PRD AD-14).
 */
import type { Metadata } from "next";

import { AdminMcpTokensView } from "@/features/admin/components/AdminMcpTokensView";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guards in app/admin/layout.tsx show this page only after the browser
// knows the account and the admin access, so a navigation here cannot be
// instant (MEMORY D-237, D-293).
export const instant = false;

/**
 * Page title of the MCP access tokens page, in the UI language of the
 * request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("adminMcpTokens");
}

/**
 * The MCP access tokens page of the admin area.
 *
 * @returns The page content.
 */
export default function AdminMcpTokensPage() {
  return <AdminMcpTokensView />;
}
