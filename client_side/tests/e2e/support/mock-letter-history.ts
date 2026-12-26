import type { Page } from "@playwright/test";

import type { LetterListItem } from "@/features/letters/letter-history";
import type { MockApiFailure } from "@/tests/e2e/support/mock-admin-authorities";
import { apiBaseUrl } from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";
import { buildLetterListPage } from "@/tests/support/letter-list-item";

/** What a test can do with the mocked letter history. */
export type MockLetterHistory = {
  /** The letters of the user, newest first; a test may change them. */
  letters: LetterListItem[];
  /** Answers every request with this error; null ends that. */
  failure: MockApiFailure | null;
  /** The page number of each request so far. */
  requestedPages: number[];
};

/**
 * Answer `GET /api/v1/letters` like API_DESIGN §4.5.
 *
 * @param page - The Playwright page.
 * @param letters - The letters of the user, newest first.
 * @returns The state of the mock; a test changes its fields.
 */
export async function mockLetterHistory(
  page: Page,
  letters: LetterListItem[],
): Promise<MockLetterHistory> {
  const letterHistory: MockLetterHistory = {
    letters,
    failure: null,
    requestedPages: [],
  };
  await page.route(
    (url) => `${url.origin}${url.pathname}` === `${apiBaseUrl}/api/v1/letters`,
    async (route) => {
      const request = route.request();
      if (request.method() === "OPTIONS") {
        await fulfillJson(route, 204);
        return;
      }
      const askedPage = Number(
        new URL(request.url()).searchParams.get("page") ?? "1",
      );
      letterHistory.requestedPages.push(askedPage);
      const { failure } = letterHistory;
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
        buildLetterListPage(letterHistory.letters, askedPage),
      );
    },
  );
  return letterHistory;
}
