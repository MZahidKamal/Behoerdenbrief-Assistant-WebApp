/**
 * E2E tests of the three loading texts (LoadingText, MEMORY D-248;
 * UI_DESIGN §10, §13; TASKS T-429): while a mocked answer is held, each
 * text shows a spinning icon and the muted text, and the icon stands
 * still with reduced motion.
 */
import type { Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { getTokenColour } from "@/tests/e2e/support/layout-helpers";
import { holdGetOwnAccount } from "@/tests/e2e/support/mock-api";
import {
  holdSupabaseRecoveryLinkCheck,
  holdSupabaseTokenRefresh,
  startLoggedIn,
  startWithExpiredSession,
} from "@/tests/e2e/support/mock-supabase-auth";
import { tallViewportHeight } from "@/tests/e2e/support/page-helpers";

/** One loading text: its name, a part of its text, and how it shows. */
type LoadingCase = {
  loadingName: string;
  loadingText: string;
  /** Open the page while the answer it waits for is held. */
  showLoadingText: (page: Page) => Promise<void>;
};

const loadingCases: LoadingCase[] = [
  {
    // The login status stays unknown (LoggedInUserRedirect).
    loadingName: "checking_login",
    loadingText: "Checking your login",
    showLoadingText: async (page) => {
      await startWithExpiredSession(page);
      await holdSupabaseTokenRefresh(page);
      await page.goto("/login");
    },
  },
  {
    // The reset link check never answers (PasswordResetFlow).
    loadingName: "checking_link",
    loadingText: "Checking the link",
    showLoadingText: async (page) => {
      await holdSupabaseRecoveryLinkCheck(page);
      await page.goto(
        "/reset-password?token_hash=invented-e2e-token-hash&type=recovery",
      );
    },
  },
  {
    // `GET /api/v1/me` never answers (UserRouteGuard).
    loadingName: "loading_account",
    loadingText: "Loading your account",
    showLoadingText: async (page) => {
      await startLoggedIn(page);
      await holdGetOwnAccount(page);
      await page.goto("/profile");
    },
  },
];

/**
 * Give the loading text with its role.
 *
 * @param page - The Playwright page.
 * @param loadingText - A part of the text.
 * @returns The loading text locator.
 */
function getLoadingText(page: Page, loadingText: string) {
  return page.getByRole("status").filter({ hasText: loadingText });
}

for (const { loadingName, loadingText, showLoadingText } of loadingCases) {
  test(`test_${loadingName}_loading_text_shows_spinning_icon_and_muted_text`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: tallViewportHeight });
    await page.emulateMedia({ reducedMotion: "no-preference" });

    await showLoadingText(page);

    const loadingTextElement = getLoadingText(page, loadingText);
    await expect(loadingTextElement).toBeVisible();
    // The icon of the text, found by its place, not by its class.
    await expect(loadingTextElement.locator("svg")).toHaveCSS(
      "animation-name",
      "spin",
    );
    await expect(loadingTextElement).toHaveCSS(
      "color",
      await getTokenColour(page, "--muted-foreground"),
    );
  });

  test(`test_${loadingName}_spinner_stands_still_with_reduced_motion`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: tallViewportHeight });
    await page.emulateMedia({ reducedMotion: "reduce" });

    await showLoadingText(page);

    // LoadingText gives the icon motion-reduce:animate-none (UI_DESIGN §13).
    const loadingTextElement = getLoadingText(page, loadingText);
    await expect(loadingTextElement).toBeVisible();
    await expect(loadingTextElement.locator("svg")).toHaveCSS(
      "animation-name",
      "none",
    );
  });

  test(`test_${loadingName}_loading_text_comes_before_16px_accent_spinner`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: tallViewportHeight });

    await showLoadingText(page);

    // design.html, loading text: the words first, then the spinner.
    const loadingTextElement = getLoadingText(page, loadingText);
    await expect(loadingTextElement).toBeVisible();
    const spinnerElement = loadingTextElement.locator("svg");
    await expect(spinnerElement).toHaveCSS("width", "16px");
    await expect(spinnerElement).toHaveCSS(
      "color",
      await getTokenColour(page, "--accent-text"),
    );
    const textEndsBeforeSpinner = await loadingTextElement.evaluate(
      (statusElement) => {
        const textRange = document.createRange();
        textRange.selectNodeContents(statusElement);
        const spinner = statusElement.querySelector("svg");
        if (spinner === null || statusElement.firstChild === spinner) {
          return false;
        }
        textRange.setEndBefore(spinner);
        return (
          textRange.getBoundingClientRect().right <=
          spinner.getBoundingClientRect().left
        );
      },
    );
    expect(textEndsBeforeSpinner).toBe(true);
  });
}
