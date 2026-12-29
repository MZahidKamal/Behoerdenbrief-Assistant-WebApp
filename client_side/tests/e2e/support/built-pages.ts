import type { Page } from "@playwright/test";

import { expect } from "@/tests/e2e/support/end-to-end-test";
import {
  buildMockAuthority,
  mockAdminAuthorities,
} from "@/tests/e2e/support/mock-admin-authorities";
import {
  mockAdminInvoices,
  mockAdminUsers,
  mockAuditLogs,
} from "@/tests/e2e/support/mock-admin-lists";
import {
  buildOwnAccountResponse,
  mockAdminAccessCheckByAssuranceLevel,
  mockGetOwnAccount,
} from "@/tests/e2e/support/mock-api";
import { mockApplicationSettings } from "@/tests/e2e/support/mock-application-settings";
import { mockKnowledgeSources } from "@/tests/e2e/support/mock-knowledge-sources";
import { mockLetterHistory } from "@/tests/e2e/support/mock-letter-history";
import { mockMcpAccessTokens } from "@/tests/e2e/support/mock-mcp-access-tokens";
import {
  buildMockTotpFactor,
  mockSupabaseMfa,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import { openHydratedPage } from "@/tests/e2e/support/page-helpers";
import {
  buildAdminInvoice,
  buildAdminUser,
  buildAuditLogEntry,
  buildMcpAccessToken,
} from "@/tests/support/admin-lists";
import { buildLetterListItem } from "@/tests/support/letter-list-item";

/** One built page of the app: its name in a test name and how to open it. */
export type BuiltPage = {
  name: string;
  path: string;
  /** Mocks of a logged-in page, before the first page load. */
  prepare?: (page: Page) => Promise<void>;
};

/**
 * Log in as an admin with the second factor, for a page with an admin list.
 *
 * @param page - The Playwright page.
 * @returns The mock of the authorities, which also checks the admin access.
 */
export async function prepareAdminListPage(page: Page) {
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
  return mockAdminAuthorities(page, [buildMockAuthority(1)]);
}

/**
 * Every built page, for the tests of parts that every page has. Add each
 * new page here, so the footer, field and contrast tests cover it.
 */
export const builtPages: BuiltPage[] = [
  { name: "start", path: "/" },
  { name: "login", path: "/login" },
  { name: "register", path: "/register" },
  { name: "verify_code", path: "/verify-code" },
  { name: "reset_password", path: "/reset-password" },
  { name: "not_found", path: "/page-that-does-not-exist" },
  {
    name: "complete_profile",
    path: "/complete-profile",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(
        page,
        buildOwnAccountResponse({
          account_status: "verified",
          is_profile_complete: false,
          address: null,
        }),
      );
    },
  },
  {
    name: "dashboard",
    path: "/dashboard",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
    },
  },
  {
    name: "profile",
    path: "/profile",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
      await mockSupabaseMfa(page);
    },
  },
  {
    name: "subscription",
    path: "/subscription",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
    },
  },
  {
    name: "reminder_settings",
    path: "/notifications",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
    },
  },
  {
    name: "letters",
    path: "/letters",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
      await mockLetterHistory(page, [
        buildLetterListItem(1, { processing_status: "ready" }),
      ]);
    },
  },
  {
    name: "upload",
    path: "/upload",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
    },
  },
  {
    name: "admin_gate",
    path: "/admin/authorities",
    prepare: async (page) => {
      await startLoggedIn(page, { assuranceLevel: "aal1", factors: [] });
      await mockSupabaseMfa(page, []);
      await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
      await mockAdminAccessCheckByAssuranceLevel(page);
    },
  },
  {
    name: "admin_authorities",
    path: "/admin/authorities",
    prepare: async (page) => {
      await startLoggedIn(page, {
        assuranceLevel: "aal2",
        factors: [buildMockTotpFactor("verified")],
      });
      await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
      await mockAdminAuthorities(page, [buildMockAuthority(1)]);
    },
  },
  {
    name: "admin_sources",
    path: "/admin/sources",
    prepare: async (page) => {
      await startLoggedIn(page, {
        assuranceLevel: "aal2",
        factors: [buildMockTotpFactor("verified")],
      });
      await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
      await mockAdminAuthorities(page, [buildMockAuthority(1)]);
      await mockKnowledgeSources(page, []);
      await mockApplicationSettings(page);
    },
  },
  {
    name: "admin_users",
    path: "/admin/users",
    prepare: async (page) => {
      await prepareAdminListPage(page);
      await mockAdminUsers(page, [buildAdminUser(1)]);
    },
  },
  {
    name: "admin_billing",
    path: "/admin/billing",
    prepare: async (page) => {
      await prepareAdminListPage(page);
      await mockAdminInvoices(page, [buildAdminInvoice(1)]);
    },
  },
  {
    name: "admin_mcp_tokens",
    path: "/admin/mcp-tokens",
    prepare: async (page) => {
      await prepareAdminListPage(page);
      await mockMcpAccessTokens(page, [buildMcpAccessToken(1)]);
    },
  },
  {
    name: "admin_audit_log",
    path: "/admin/audit-log",
    prepare: async (page) => {
      await prepareAdminListPage(page);
      await mockAuditLogs(page, [buildAuditLogEntry(1)]);
    },
  },
];

/**
 * Open a built page and wait for its title; the start page has none
 * (MEMORY K-84).
 *
 * @param page - The Playwright page.
 * @param builtPage - The page to open.
 */
export async function openBuiltPage(
  page: Page,
  builtPage: BuiltPage,
): Promise<void> {
  await openHydratedPage(page, builtPage.path);
  if (builtPage.name !== "start") {
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  }
}
