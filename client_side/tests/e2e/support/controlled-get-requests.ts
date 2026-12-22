import type { Page, Route } from "@playwright/test";

import { expect } from "@/tests/e2e/support/end-to-end-test";
import { apiBaseUrl } from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";

/**
 * Build an API error as Problem Details (API_DESIGN §3). A 4xx error is
 * not repeated by the query itself (lib/query-client).
 *
 * @param status - The HTTP status.
 * @param code - The API error code.
 * @returns The body of the answer.
 */
export function buildMockProblem(status: number, code: string) {
  return {
    type: "about:blank",
    title: "Invented E2E error",
    status,
    detail: "Invented E2E error detail.",
    code,
  };
}

/**
 * Take every `GET` of one API path and answer each one only when the test
 * says so.
 *
 * @param page - The Playwright page.
 * @param path - The API path, for example `/api/v1/me`.
 * @returns The number of requests so far, and a function that answers the
 *   oldest open request.
 */
export async function controlGetRequests(page: Page, path: string) {
  const openRoutes: Route[] = [];
  let requestCount = 0;
  await page.route(
    (url) => url.href === `${apiBaseUrl}${path}`,
    async (route) => {
      if (route.request().method() === "OPTIONS") {
        await fulfillJson(route, 204);
        return;
      }
      requestCount += 1;
      openRoutes.push(route);
    },
  );
  return {
    getRequestCount: () => requestCount,
    answerOldestRequest: async (status: number, body: unknown) => {
      await expect.poll(() => openRoutes.length).toBeGreaterThan(0);
      await fulfillJson(openRoutes.shift() as Route, status, body);
    },
  };
}
