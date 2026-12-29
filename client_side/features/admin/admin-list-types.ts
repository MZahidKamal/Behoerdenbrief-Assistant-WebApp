/**
 * Types of the admin lists of users, invoices and audit entries (API_DESIGN
 * §5.7, §5.8), from the generated API types.
 */
import type { components } from "@/lib/api/schema";

/** One account in the users list. */
export type AdminUser = components["schemas"]["AdminUserResponse"];

/** One invoice of any user. */
export type AdminInvoice = components["schemas"]["AdminInvoiceResponse"];

/** The state of an invoice. */
export type InvoiceStatus = components["schemas"]["InvoiceStatus"];

/** One entry of the audit log. */
export type AuditLogEntry = components["schemas"]["AdminAuditLogResponse"];

/** One MCP access token in the list; it never holds the token itself. */
export type McpAccessToken = components["schemas"]["McpAccessTokenResponse"];

/** The body that creates an MCP access token. */
export type McpAccessTokenCreateRequest =
  components["schemas"]["McpAccessTokenCreateRequest"];

/** What an admin did. */
export type AuditActionType = components["schemas"]["AdminAuditActionType"];

/** Every state of an invoice, in the order of the filter. */
export const invoiceStatuses = [
  "draft",
  "open",
  "paid",
  "uncollectible",
  "void",
] as const satisfies readonly InvoiceStatus[];

/** Every action, in the order of the filter. */
export const auditActionTypes = [
  "create",
  "update",
  "delete",
  "view",
] as const satisfies readonly AuditActionType[];

/**
 * The tables that write audit entries today, in the order of the filter. An
 * entry of another table shows its raw name.
 */
export const auditedTables = [
  "authorities",
  "knowledge_sources",
  "application_settings",
  "mcp_access_tokens",
  "users",
  "invoices",
] as const;
