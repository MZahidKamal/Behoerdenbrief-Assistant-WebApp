import { expect, test as playwrightTest } from "@playwright/test";

import { recordStandstillEvidence } from "@/tests/e2e/support/standstill-evidence";

// The invented public addresses of playwright.config.ts: port 54399 is
// Supabase Auth, port 54398 the backend API. Nothing listens there.
const inventedServiceAddressPattern = /^http:\/\/127\.0\.0\.1:5439[89]\//;

/** The fixtures that every E2E test gets. */
type GuardFixtures = {
  /** Fails the test after any request to an invented address that no
   *  test answered. */
  unmockedServiceRequestGuard: void;
  /** Adds evidence to the report when a test ends by its time limit. */
  standstillEvidence: void;
};

/**
 * The Playwright `test` with a guard against unmocked service calls. A
 * request to the invented Supabase or API address that the test did not
 * answer with `page.route` is recorded, aborted, and fails the test at its
 * end. A `page.route` handler runs before this context route, so a mocked
 * request never reaches the guard.
 */
export const test = playwrightTest.extend<GuardFixtures>({
  unmockedServiceRequestGuard: [
    async ({ context }, runTest) => {
      const unmockedRequests: string[] = [];
      await context.route(inventedServiceAddressPattern, async (route) => {
        const request = route.request();
        unmockedRequests.push(`${request.method()} ${request.url()}`);
        await route.abort();
      });

      await runTest();

      expect(unmockedRequests, "requests that no test mocked").toEqual([]);
    },
    { auto: true },
  ],
  // A frozen page tells nothing after it is closed, so this fixture asks it
  // before. The visual tests connect to a browser in a container and stay as
  // they are: nothing new may touch their pictures (MEMORY K-81).
  standstillEvidence: [
    async ({ context, connectOptions }, runTest, testInfo) => {
      if (connectOptions !== undefined) {
        await runTest();
        return;
      }
      const recorder = recordStandstillEvidence(context);

      await runTest();

      if (testInfo.status === "timedOut") {
        try {
          const evidence = {
            worker: testInfo.workerIndex,
            place: testInfo.parallelIndex,
            ...(await recorder.collect()),
          };
          await testInfo.attach("standstill-evidence", {
            body: JSON.stringify(evidence, null, 2),
            contentType: "application/json",
          });
        } catch {
          // The test has already failed; missing evidence changes nothing.
        }
      }
    },
    { auto: true },
  ],
});

export { expect };
