import type { Page } from "@playwright/test";

import type {
  AdminInvoice,
  AdminUser,
  AuditLogEntry,
} from "@/features/admin/admin-list-types";
import type { MockApiFailure } from "@/tests/e2e/support/mock-admin-authorities";
import { apiBaseUrl } from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";
import { buildAdminListPage } from "@/tests/support/admin-lists";

/** What a test can do with one mocked admin list. */
export type MockAdminList = {
  /** Give the query of every request so far, in order. */
  getSentQueries: () => Array<Record<string, string>>;
  /** Answer the next request with an error, or not at all. */
  failNext: (failure: MockApiFailure | "noConnection") => void;
  /** Answer every later request with this error. */
  refuseEveryRequest: (failure: MockApiFailure) => void;
};

/**
 * Answer one admin list like API_DESIGN §5.7 and §5.8, with pages of 20.
 *
 * @param page - The Playwright page.
 * @param listName - The last part of the path.
 * @param rows - All rows of the list, in their order.
 * @param fits - True for a row that fits the sent query.
 * @returns The controls of the mock.
 */
async function mockAdminList<TRow>(
  page: Page,
  listName: "users" | "invoices" | "audit-logs",
  rows: readonly TRow[],
  fits: (row: TRow, query: Record<string, string>) => boolean,
): Promise<MockAdminList> {
  const sentQueries: Array<Record<string, string>> = [];
  let nextFailure: MockApiFailure | "noConnection" | null = null;
  let refusal: MockApiFailure | null = null;

  await page.route(
    (url) =>
      url.origin === new URL(apiBaseUrl).origin &&
      url.pathname === `/api/v1/admin/${listName}`,
    async (route) => {
      const request = route.request();
      if (request.method() === "OPTIONS") {
        await fulfillJson(route, 204);
        return;
      }
      const query = Object.fromEntries(new URL(request.url()).searchParams);
      sentQueries.push(query);

      const failure = refusal ?? nextFailure;
      nextFailure = null;
      if (failure === "noConnection") {
        await route.abort("connectionfailed");
        return;
      }
      if (failure !== null) {
        await fulfillJson(route, failure.status, {
          type: "about:blank",
          title: "Invented E2E error",
          status: failure.status,
          detail: "Invented E2E error detail.",
          code: failure.code,
        });
        return;
      }
      await fulfillJson(
        route,
        200,
        buildAdminListPage(
          rows.filter((row) => fits(row, query)),
          Number(query.page ?? "1"),
        ),
      );
    },
  );

  return {
    getSentQueries: () => [...sentQueries],
    failNext: (failure) => {
      nextFailure = failure;
    },
    refuseEveryRequest: (failure) => {
      refusal = failure;
    },
  };
}

/** Tell if a sent filter is missing or has the value of the row. */
function isSameOrMissing(sentValue: string | undefined, rowValue: unknown) {
  return sentValue === undefined || sentValue === rowValue;
}

/** Tell if a time lies in the sent period; both days are included. */
function isInPeriod(time: string | null, query: Record<string, string>) {
  // The invented times lie in the middle of a day, so the UTC day is the
  // day in Berlin too.
  const day = time?.slice(0, 10);
  if (query.from === undefined && query.to === undefined) {
    return true;
  }
  return (
    day !== undefined &&
    day >= (query.from ?? "0000-01-01") &&
    day <= (query.to ?? "9999-12-31")
  );
}

/**
 * Answer the users list; the search finds the beginning of the customer
 * number or the email.
 *
 * @param page - The Playwright page.
 * @param users - All accounts.
 * @returns The controls of the mock.
 */
export function mockAdminUsers(
  page: Page,
  users: readonly AdminUser[],
): Promise<MockAdminList> {
  return mockAdminList(page, "users", users, (user, { search = "" }) =>
    [user.customer_number, user.email ?? ""].some((value) =>
      value.toLowerCase().startsWith(search.toLowerCase()),
    ),
  );
}

/**
 * Answer the invoices list with its filters.
 *
 * @param page - The Playwright page.
 * @param invoices - All invoices.
 * @returns The controls of the mock.
 */
export function mockAdminInvoices(
  page: Page,
  invoices: readonly AdminInvoice[],
): Promise<MockAdminList> {
  return mockAdminList(
    page,
    "invoices",
    invoices,
    (invoice, query) =>
      isSameOrMissing(query.invoice_status, invoice.invoice_status) &&
      isInPeriod(invoice.issued_at, query),
  );
}

/**
 * Answer the audit log with its filters.
 *
 * @param page - The Playwright page.
 * @param entries - All entries.
 * @returns The controls of the mock.
 */
export function mockAuditLogs(
  page: Page,
  entries: readonly AuditLogEntry[],
): Promise<MockAdminList> {
  return mockAdminList(
    page,
    "audit-logs",
    entries,
    (entry, query) =>
      isSameOrMissing(query.admin_user_id, entry.admin_user_id) &&
      isSameOrMissing(query.action_type, entry.action_type) &&
      isSameOrMissing(query.target_table, entry.target_table) &&
      isInPeriod(entry.created_at, query),
  );
}
