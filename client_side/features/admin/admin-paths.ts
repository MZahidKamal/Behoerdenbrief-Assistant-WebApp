/**
 * Paths of the admin area and the links of its navigation (SCREENS S-16,
 * UI_DESIGN §7.3, MEMORY D-293).
 */
import {
  BookOpen,
  Building2,
  KeyRound,
  ReceiptText,
  ScrollText,
  Users,
  type LucideIcon,
} from "lucide-react";

/** The first page of the admin area; `/admin` redirects here. */
export const adminAuthoritiesPath = "/admin/authorities";

/** The page of the knowledge sources (SCREENS S-18). */
export const adminKnowledgeSourcesPath = "/admin/sources";

/** The page of the accounts (SCREENS S-21). */
export const adminUsersPath = "/admin/users";

/** The page of all invoices (SCREENS S-22). */
export const adminBillingPath = "/admin/billing";

/** The page of the MCP access tokens (SCREENS S-23). */
export const adminMcpTokensPath = "/admin/mcp-tokens";

/** The page of the audit log (SCREENS S-24). */
export const adminAuditLogPath = "/admin/audit-log";

/** One link of the admin navigation. */
export type AdminNavigationItem = {
  /** The path the link opens. */
  path: string;
  /** The key of the link text in the `adminNavigation` messages. */
  messageKey:
    | "authoritiesLink"
    | "knowledgeSourcesLink"
    | "usersLink"
    | "billingLink"
    | "mcpTokensLink"
    | "auditLogLink";
  /** The decorative icon before the text (S-16 v1.3 spec.md §2.2). */
  icon: LucideIcon;
};

/**
 * The links of the admin navigation, in their order. Each later admin task
 * adds its own page here, so no link points to a page that is not built.
 */
export const adminNavigationItems: readonly AdminNavigationItem[] = [
  { path: adminAuthoritiesPath, messageKey: "authoritiesLink", icon: Building2 },
  {
    path: adminKnowledgeSourcesPath,
    messageKey: "knowledgeSourcesLink",
    icon: BookOpen,
  },
  { path: adminUsersPath, messageKey: "usersLink", icon: Users },
  { path: adminBillingPath, messageKey: "billingLink", icon: ReceiptText },
  { path: adminMcpTokensPath, messageKey: "mcpTokensLink", icon: KeyRound },
  { path: adminAuditLogPath, messageKey: "auditLogLink", icon: ScrollText },
];
