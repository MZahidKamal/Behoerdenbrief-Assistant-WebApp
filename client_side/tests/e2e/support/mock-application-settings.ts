import type { Page } from "@playwright/test";

import type { MockApiFailure } from "@/tests/e2e/support/mock-admin-authorities";
import { apiBaseUrl } from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";

/** What a test can do with the mocked settings endpoints. */
export type MockApplicationSettings = {
  /** Give the JSON body of every `PATCH` so far, in order. */
  getSentBodies: () => unknown[];
  /** Change the stored number, like another admin does. */
  setIntervalDays: (intervalDays: number) => void;
  /** Answer every later request of this method with an error; null ends it. */
  refuse: (method: "GET" | "PATCH", failure: MockApiFailure | null) => void;
  /** Hold the answer of the next `PATCH` until the returned function runs. */
  holdNextPatch: () => () => void;
};

/**
 * Answer the settings endpoints like API_DESIGN §5.4.
 *
 * @param page - The Playwright page.
 * @param initialIntervalDays - The number that is stored at the start.
 * @returns The controls of the mock.
 */
export async function mockApplicationSettings(
  page: Page,
  initialIntervalDays = 30,
): Promise<MockApplicationSettings> {
  let intervalDays = initialIntervalDays;
  let heldPatchAnswer: Promise<void> | null = null;
  const sentBodies: unknown[] = [];
  const refusals = new Map<string, MockApiFailure>();

  await page.route(
    (url) =>
      url.origin === new URL(apiBaseUrl).origin &&
      url.pathname === "/api/v1/admin/settings",
    async (route) => {
      const method = route.request().method();
      if (method === "OPTIONS") {
        await fulfillJson(route, 204);
        return;
      }
      if (method === "PATCH") {
        sentBodies.push(route.request().postDataJSON());
        const heldAnswer = heldPatchAnswer;
        heldPatchAnswer = null;
        await heldAnswer;
      }
      const refusal = refusals.get(method);
      if (refusal !== undefined) {
        await fulfillJson(route, refusal.status, {
          type: "about:blank",
          title: "Invented E2E error",
          status: refusal.status,
          detail: "Invented E2E error detail.",
          code: refusal.code,
        });
        return;
      }
      if (method === "PATCH") {
        const body = route.request().postDataJSON() as {
          recrawl_interval_days: number;
        };
        intervalDays = body.recrawl_interval_days;
      }
      await fulfillJson(route, 200, { recrawl_interval_days: intervalDays });
    },
  );

  return {
    getSentBodies: () => sentBodies,
    setIntervalDays: (newIntervalDays) => {
      intervalDays = newIntervalDays;
    },
    refuse: (method, failure) => {
      if (failure === null) {
        refusals.delete(method);
      } else {
        refusals.set(method, failure);
      }
    },
    holdNextPatch: () => {
      let releaseAnswer: () => void = () => {};
      heldPatchAnswer = new Promise<void>((resolve) => {
        releaseAnswer = resolve;
      });
      return () => {
        releaseAnswer();
      };
    },
  };
}
