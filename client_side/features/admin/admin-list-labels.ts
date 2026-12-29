/**
 * The message keys and Badge variants of the admin lists (SCREENS S-21, S-22,
 * S-24). A status is always a word; the colour of the badge only repeats it.
 * The server can be newer than this page, so an unknown value has a text too.
 */
import type { BadgeVariant } from "@/components/ui/Badge";
import {
  auditedTables,
  type AdminUser,
  type AuditActionType,
  type InvoiceStatus,
} from "@/features/admin/admin-list-types";

type AccountStatus = AdminUser["account_status"];

/** The message key of each invoice status. */
export const invoiceStatusMessageKeys = {
  draft: "statusDraft",
  open: "statusOpen",
  paid: "statusPaid",
  uncollectible: "statusUncollectible",
  void: "statusVoid",
} as const satisfies Record<InvoiceStatus, string>;

const invoiceStatusBadgeVariants = {
  draft: "neutral",
  open: "info",
  paid: "success",
  uncollectible: "destructive",
  void: "neutral",
} as const satisfies Record<InvoiceStatus, BadgeVariant>;

const accountStatusMessageKeys = {
  registered: "accountRegistered",
  verified: "accountVerified",
  active: "accountActive",
  deleted: "accountDeleted",
  purged: "accountPurged",
} as const satisfies Record<AccountStatus, string>;

const accountStatusBadgeVariants = {
  registered: "neutral",
  verified: "info",
  active: "success",
  deleted: "neutral",
  purged: "neutral",
} as const satisfies Record<AccountStatus, BadgeVariant>;

/** The message key of each action of the audit log. */
export const auditActionMessageKeys = {
  create: "actionCreate",
  update: "actionUpdate",
  delete: "actionDelete",
  view: "actionView",
} as const satisfies Record<AuditActionType, string>;

/** The message key of each table that writes audit entries. */
export const auditTableMessageKeys = {
  authorities: "tableAuthorities",
  knowledge_sources: "tableKnowledgeSources",
  application_settings: "tableApplicationSettings",
  mcp_access_tokens: "tableMcpAccessTokens",
  users: "tableUsers",
  invoices: "tableInvoices",
} as const satisfies Record<(typeof auditedTables)[number], string>;

/**
 * Give the badge of an invoice status.
 *
 * @param invoiceStatus - The status of the API.
 * @returns The look and the message key.
 */
export function getInvoiceStatusDisplay(invoiceStatus: InvoiceStatus) {
  return Object.hasOwn(invoiceStatusMessageKeys, invoiceStatus)
    ? {
        badgeVariant: invoiceStatusBadgeVariants[invoiceStatus],
        textKey: invoiceStatusMessageKeys[invoiceStatus],
      }
    : ({ badgeVariant: "neutral", textKey: "statusUnknown" } as const);
}

/**
 * Give the badge of an account status.
 *
 * @param accountStatus - The status of the API.
 * @returns The look and the message key.
 */
export function getAccountStatusDisplay(accountStatus: AccountStatus) {
  return Object.hasOwn(accountStatusMessageKeys, accountStatus)
    ? {
        badgeVariant: accountStatusBadgeVariants[accountStatus],
        textKey: accountStatusMessageKeys[accountStatus],
      }
    : ({ badgeVariant: "neutral", textKey: "accountUnknown" } as const);
}

/**
 * Give the message key of an audited table.
 *
 * @param targetTable - The table name of an entry.
 * @returns The key, or null for a table without a text; the page then shows
 *   the raw name.
 */
export function getAuditTableMessageKey(targetTable: string) {
  const knownTable = auditedTables.find((table) => table === targetTable);
  return knownTable === undefined ? null : auditTableMessageKeys[knownTable];
}
