import { expect, test as playwrightTest } from "@playwright/test";

// The invented public addresses of playwright.config.ts: port 54399 is
// Supabase Auth, port 54398 the backend API. Nothing listens there.
const inventedServiceAddressPattern = /^http:\/\/127\.0\.0\.1:5439[89]\//;

/** The fixtures that every E2E test gets. */
type GuardFixtures = {
  /** Fails the test after any request to an invented address that no
   *  test answered. */
  unmockedServiceRequestGuard: void;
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
});

export { expect };
