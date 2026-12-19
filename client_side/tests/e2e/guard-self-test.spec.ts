/**
 * Self-test of the guard in tests/e2e/support/end-to-end-test.ts: a
 * request to an invented service address that no test mocked must fail
 * the test. `test.fail()` expects the failure, so this test passes only
 * while the guard works.
 */
import { test } from "@/tests/e2e/support/end-to-end-test";
import { openHydratedPage } from "@/tests/e2e/support/page-helpers";

test("test_guard_fails_test_when_request_to_invented_api_is_not_mocked", async ({
  page,
}) => {
  test.fail();
  await openHydratedPage(page, "/login");

  // Nothing mocks this request; the guard aborts and records it.
  await page.evaluate(async () => {
    await fetch("http://127.0.0.1:54398/api/v1/me").catch(() => undefined);
  });
});
