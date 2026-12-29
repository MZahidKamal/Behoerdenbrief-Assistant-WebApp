/**
 * Invented rows of the admin lists (API_DESIGN §5.7 to §5.9) and an envelope
 * with pages of 20, for the component tests and the E2E mocks.
 */
import type {
  AdminInvoice,
  AdminUser,
  AuditLogEntry,
  McpAccessToken,
} from "@/features/admin/admin-list-types";

const pageSize = 20;

/** The two invented admins of the audit log. */
export const firstAdmin = {
  admin_user_id: "7a1b0000-0000-4000-8000-000000000001",
  admin_customer_number: "C-000001",
};
export const secondAdmin = {
  admin_user_id: "7a1b0000-0000-4000-8000-000000000002",
  admin_customer_number: "C-000002",
};

/**
 * Build an account of the users list.
 *
 * @param number - A number that makes the id and the values different.
 * @param changedFields - Fields that differ from the default.
 * @returns The account: active, with a running subscription.
 */
export function buildAdminUser(
  number: number,
  changedFields: Partial<AdminUser> = {},
): AdminUser {
  const sixDigits = String(number).padStart(6, "0");
  return {
    user_id: `6b0d0000-0000-4000-8000-${String(number).padStart(12, "0")}`,
    customer_number: `C-${sixDigits}`,
    email: `person${number}@example.test`,
    first_name: "Amina",
    last_name: `Rahman${number}`,
    account_status: "active",
    subscription_status: "active",
    transaction_count: 12,
    download_count: 9,
    // Late in the evening in UTC, so the day in Berlin is the next one.
    created_at: "2026-11-30T23:30:00Z",
    ...changedFields,
  };
}

/**
 * Build an invoice of the invoices list.
 *
 * @param number - A number that makes the invoice number different.
 * @param changedFields - Fields that differ from the default.
 * @returns The invoice: paid with PayPal.
 */
export function buildAdminInvoice(
  number: number,
  changedFields: Partial<AdminInvoice> = {},
): AdminInvoice {
  return {
    invoice_number: `INVENTED-${String(number).padStart(4, "0")}`,
    customer_number: "C-000123",
    amount_cents: 499,
    currency: "EUR",
    invoice_status: "paid",
    payment_method_type: "paypal",
    issued_at: "2026-12-01T10:00:00Z",
    paid_at: "2026-12-02T10:00:00Z",
    ...changedFields,
  };
}

/** The changed fields of a draft invoice: no number and no date yet. */
export const draftInvoiceFields: Partial<AdminInvoice> = {
  invoice_number: null,
  invoice_status: "draft",
  payment_method_type: null,
  issued_at: null,
  paid_at: null,
};

/**
 * Build an entry of the audit log.
 *
 * @param number - A number that makes the id different.
 * @param changedFields - Fields that differ from the default.
 * @returns The entry: the first admin turned an authority off.
 */
export function buildAuditLogEntry(
  number: number,
  changedFields: Partial<AuditLogEntry> = {},
): AuditLogEntry {
  return {
    id: `8a1b0000-0000-4000-8000-${String(number).padStart(12, "0")}`,
    ...firstAdmin,
    action_type: "update",
    target_table: "authorities",
    target_id: "9a1b0000-0000-4000-8000-000000000001",
    change_details: { is_active: { old: true, new: false } },
    created_at: "2026-12-28T08:05:07Z",
    ...changedFields,
  };
}

/** An invented full token; it has not the form of a real one. */
export const inventedFullToken = "invented full token of a test, not real";

/**
 * Build an MCP access token of the list (API_DESIGN §5.9).
 *
 * @param number - A number that makes the id, the name and the prefix differ.
 * @param changedFields - Fields that differ from the default.
 * @returns The token: valid, never used, without an expiry.
 */
export function buildMcpAccessToken(
  number: number,
  changedFields: Partial<McpAccessToken> = {},
): McpAccessToken {
  return {
    id: `5c1b0000-0000-4000-8000-${String(number).padStart(12, "0")}`,
    partner_name: `Invented partner ${number}`,
    token_prefix: `prefix-${number}`,
    created_at: "2026-12-28T08:05:00Z",
    expires_at: null,
    last_used_at: null,
    revoked_at: null,
    is_valid: true,
    ...changedFields,
  };
}

/**
 * Cut one page out of a list, like the API does (API_DESIGN §1.6).
 *
 * @param items - All rows that fit.
 * @param page - The asked page, starting at 1.
 * @returns The envelope with the rows of this page.
 */
export function buildAdminListPage<TItem>(items: readonly TItem[], page = 1) {
  const firstIndex = (page - 1) * pageSize;
  return {
    items: items.slice(firstIndex, firstIndex + pageSize),
    page,
    page_size: pageSize,
    total_items: items.length,
    total_pages: Math.ceil(items.length / pageSize),
  };
}
