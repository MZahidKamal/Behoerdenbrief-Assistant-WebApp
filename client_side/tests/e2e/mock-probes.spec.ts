/**
 * Probes of the E2E setup that other tests rely on: a mocked Supabase
 * session logs the user in without any real service, and a touch context
 * makes the CSS query (pointer: coarse) match, which the Tailwind
 * `pointer-coarse:` variant uses for the touch sizes.
 */
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { mockGetOwnAccount } from "@/tests/e2e/support/mock-api";
import {
  holdSupabaseTokenRefresh,
  startLoggedIn,
  startWithExpiredSession,
} from "@/tests/e2e/support/mock-supabase-auth";

test("test_mocked_session_shows_logout_on_dashboard_without_unmocked_calls", async ({
  page,
}) => {
  await startLoggedIn(page);
  await mockGetOwnAccount(page);

  await page.goto("/dashboard");

  // The guard fixture fails the test at its end if any request to the
  // invented services was not mocked.
  await expect(page.getByRole("button", { name: "Log out" })).toBeVisible();
  await expect(page.locator("a.link-card")).toHaveText(["Profile", "Reminders"]);
  await expect(page.locator("a.link-card").first()).toBeVisible();
  await expect(page).toHaveURL(/\/dashboard$/);
});

test("test_held_token_refresh_keeps_login_status_loading", async ({ page }) => {
  await startWithExpiredSession(page);
  await holdSupabaseTokenRefresh(page);
  const refreshRequest = page.waitForRequest(
    (request) =>
      request.method() === "POST" &&
      request.url().endsWith("/token?grant_type=refresh_token"),
  );

  await page.goto("/login");
  await refreshRequest;

  // The refresh never answers, so the login page shows only the loading
  // text; login-page.spec.ts relies on this for "checking the login".
  await expect(
    page.getByRole("status").filter({ hasText: "Checking your login" }),
  ).toBeVisible();
  await expect(page.locator("#login-email")).toHaveCount(0);
});

test.describe("touch context", () => {
  test.use({ hasTouch: true, isMobile: true });

  test("test_touch_context_matches_pointer_coarse_media_query", async ({
    page,
  }) => {
    await page.goto("/login");

    const isPointerCoarse = await page.evaluate(
      () => window.matchMedia("(pointer: coarse)").matches,
    );

    expect(isPointerCoarse).toBe(true);
  });
});
