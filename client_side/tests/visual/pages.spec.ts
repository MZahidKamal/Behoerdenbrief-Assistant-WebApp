/**
 * Visual regression tests (TASKS T-450): every built page and the Design
 * System states that built pages show, compared with the baselines in
 * __screenshots__/, in the light and the dark theme, in English and
 * Bengali. Pages at the four widths of DESIGN_HANDOFF §8.1, states at
 * 1440 and 375 px, focus states as small clips at 1440 px. A baseline
 * changes only after an approved design change (RULES §10.4).
 */
import type { Locator, Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  buildMockAuthority,
  mockAdminAuthorities,
} from "@/tests/e2e/support/mock-admin-authorities";
import {
  buildOwnAccountResponse,
  holdGetOwnAccount,
  mockAdminAccessCheck,
  mockAdminAccessCheckByAssuranceLevel,
  mockGetOwnAccount,
  mockGetOwnAccountError,
} from "@/tests/e2e/support/mock-api";
import {
  buildMockTotpFactor,
  mockSupabaseMfa,
  mockSupabasePasswordLoginRefusal,
  mockSupabaseRecoveryLinkCheck,
  mockUserEmail,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  type EndToEndLocale,
  openPageAtWidth,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import {
  setVisualLocaleCookie,
  stopBrowserClock,
  waitForStablePage,
} from "@/tests/visual/support/visual-page";

// The four widths of DESIGN_HANDOFF §8.1 (UI_DESIGN §7.1).
const pageWidths = [1440, 1024, 768, 375];
// A state changes a small part of a page: the widest and the narrowest.
const stateWidths = [1440, 375];
const themes = ["light", "dark"] as const;
const locales: EndToEndLocale[] = ["en", "bn"];

// Space around a focused element in its clip, so the 2 px ring with its
// 2 px offset and the 4 px input halo are inside.
const focusClipMargin = 12;

/** One screen: how to open it and when it is complete. */
type VisualCase = {
  /** The name in the test name and the baseline file names. */
  name: string;
  path: string;
  /** Mocks and stored values, before the first page load. */
  prepare?: (page: Page) => Promise<void>;
  /** What the test does on the page before the screenshot. */
  act?: (page: Page) => Promise<void>;
  /** The element that shows that the screen is complete. */
  readyElement: (page: Page) => Locator;
  /** True when the screen waits for a request that never answers. */
  holdsRequest?: boolean;
};

/** One focus state on the login page, as a small clip. */
type FocusCase = {
  name: string;
  act?: (page: Page) => Promise<void>;
  focusedElement: (page: Page) => Locator;
};

const getPageTitle = (page: Page) => page.getByRole("heading", { level: 1 });

// The header menu triggers in their order: language switch, then theme
// switch (MEMORY D-249, D-299); Log out opens no menu.
const getHeaderMenuTrigger = (page: Page, index: number) =>
  page.locator("header button[aria-haspopup='menu']").nth(index);

/**
 * Start as the invented, logged-in user with a complete profile.
 *
 * @param page - The Playwright page.
 */
async function startAsUser(page: Page): Promise<void> {
  await startLoggedIn(page);
  await mockGetOwnAccount(page, buildOwnAccountResponse());
  // The security card reads the 2FA state (MEMORY D-292).
  await mockSupabaseMfa(page);
}

/**
 * Start as the invented, logged-in user with 2FA on.
 *
 * @param page - The Playwright page.
 */
async function startAsUserWithTwoFactor(page: Page): Promise<void> {
  const factors = [buildMockTotpFactor("verified")];
  await startLoggedIn(page, { assuranceLevel: "aal2", factors });
  await mockGetOwnAccount(page, buildOwnAccountResponse());
  await mockSupabaseMfa(page, factors);
}

/**
 * Start as the invented admin with 2FA, whose admin check is refused.
 *
 * @param page - The Playwright page.
 * @param refusal - The status and the error code of the answer.
 * @param refusal.status - The HTTP status.
 * @param refusal.code - The API error code.
 */
async function startAsAdminWithRefusal(
  page: Page,
  refusal: { status: number; code: string },
): Promise<void> {
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
  await mockAdminAccessCheck(page, refusal);
}

/**
 * Open the form of a profile section with the keyboard, so no mouse
 * pointer rests on a control in the screenshot.
 *
 * @param page - The Playwright page.
 * @param titleId - The id of the section title.
 */
async function openSectionForm(page: Page, titleId: string): Promise<void> {
  await page
    .locator(`section[aria-labelledby='${titleId}'] button`)
    .first()
    .press("Enter");
}

/**
 * Submit a form with the Enter key in one of its fields, so no mouse
 * pointer rests on a control in the screenshot.
 *
 * @param field - A field of the form.
 */
async function submitWithEnter(field: Locator): Promise<void> {
  await field.press("Enter");
}

const pageCases: VisualCase[] = [
  { name: "login", path: "/login", readyElement: getPageTitle },
  { name: "register", path: "/register", readyElement: getPageTitle },
  { name: "verify_code", path: "/verify-code", readyElement: getPageTitle },
  { name: "reset_request", path: "/reset-password", readyElement: getPageTitle },
  {
    name: "reset_new_password",
    path: "/reset-password?token_hash=invented-e2e-token-hash&type=recovery",
    prepare: mockSupabaseRecoveryLinkCheck,
    readyElement: (page) => page.locator("input[type='password']").first(),
  },
  {
    // A verified account without an address (UserRouteGuard).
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
    readyElement: getPageTitle,
  },
  {
    // With the numbers of the usage card, not its loading text.
    name: "dashboard",
    path: "/dashboard",
    prepare: startAsUser,
    readyElement: (page) => page.getByRole("progressbar"),
  },
  {
    name: "profile",
    path: "/profile",
    prepare: startAsUser,
    readyElement: (page) => page.getByRole("heading", { level: 2 }).first(),
  },
  {
    // S-16: an admin without 2FA sees the 2FA gate (MEMORY D-300).
    name: "admin_gate",
    path: "/admin/authorities",
    prepare: async (page) => {
      await startLoggedIn(page, { assuranceLevel: "aal1", factors: [] });
      await mockSupabaseMfa(page, []);
      await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
      await mockAdminAccessCheckByAssuranceLevel(page);
    },
    readyElement: getPageTitle,
  },
  {
    // S-17: an admin with 2FA at aal2 and two authorities (MEMORY D-301).
    name: "admin_authorities",
    path: "/admin/authorities",
    prepare: async (page) => {
      await startLoggedIn(page, {
        assuranceLevel: "aal2",
        factors: [buildMockTotpFactor("verified")],
      });
      await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
      await mockAdminAuthorities(page, [
        buildMockAuthority(1),
        buildMockAuthority(2, { description: "Invented description." }),
      ]);
    },
    readyElement: (page) => page.getByRole("heading", { name: "Behörde 2" }),
  },
  {
    name: "not_found",
    path: "/page-that-does-not-exist",
    readyElement: getPageTitle,
  },
];

const stateCases: VisualCase[] = [
  {
    // The login error alert after a refused login.
    name: "login_refused",
    path: "/login",
    prepare: (page) => mockSupabasePasswordLoginRefusal(page, 400),
    act: async (page) => {
      await page.locator("#login-email").fill(mockUserEmail);
      await page.locator("#login-password").fill("invented-e2e-passphrase");
      await submitWithEnter(page.locator("#login-password"));
    },
    readyElement: (page) => page.locator("[data-slot='alert']"),
  },
  {
    // Field errors, invalid inputs and the error summary.
    name: "register_errors",
    path: "/register",
    act: async (page) => {
      await submitWithEnter(page.locator("form input").first());
    },
    readyElement: (page) => page.locator("[aria-invalid='true']").first(),
  },
  {
    name: "language_menu",
    path: "/login",
    act: async (page) => {
      await getHeaderMenuTrigger(page, 0).press("Enter");
    },
    readyElement: (page) => page.getByRole("menu"),
  },
  {
    name: "theme_menu",
    path: "/login",
    act: async (page) => {
      await getHeaderMenuTrigger(page, 1).press("Enter");
    },
    readyElement: (page) => page.getByRole("menu"),
  },
  {
    // The loading text while GET /api/v1/me does not answer.
    name: "profile_loading",
    path: "/profile",
    prepare: async (page) => {
      await startLoggedIn(page);
      await holdGetOwnAccount(page);
    },
    readyElement: (page) => page.getByRole("status").first(),
    holdsRequest: true,
  },
  {
    // The error alert with "Try again" when GET /api/v1/me fails; a 4xx
    // answer, so the query does not try again by itself.
    name: "account_error",
    path: "/profile",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccountError(page, 429, "rate_limited");
    },
    readyElement: (page) => page.locator("[data-slot='alert'] button"),
  },
  {
    // S-13: the personal data form in place of the read view.
    name: "profile_personal_data_form",
    path: "/profile",
    prepare: startAsUser,
    act: (page) => openSectionForm(page, "profile-personal-data-title"),
    readyElement: (page) => page.locator("#personal-data-city"),
  },
  {
    // S-13: the password form with its 2FA code field, above "2FA on".
    name: "profile_password_form",
    path: "/profile",
    prepare: startAsUserWithTwoFactor,
    act: (page) => openSectionForm(page, "profile-security-title"),
    readyElement: (page) => page.locator("#password-change-second-factor-code"),
  },
  {
    // S-13: the code check with the filled red button.
    name: "profile_turn_off_2fa",
    path: "/profile",
    prepare: startAsUserWithTwoFactor,
    act: (page) => openSectionForm(page, "two-factor-title"),
    readyElement: (page) => page.locator("#two-factor-turn-off-code"),
  },
  {
    // S-16: the alert with "Try again" when the admin check fails; a 4xx
    // answer, so the query does not try again by itself.
    name: "admin_check_error",
    path: "/admin/authorities",
    prepare: (page) =>
      startAsAdminWithRefusal(page, { status: 429, code: "rate_limited" }),
    readyElement: (page) => page.locator("main [data-slot='alert']"),
  },
  {
    // S-16: the admin session is over after 8 hours.
    name: "admin_session_expired",
    path: "/admin/authorities",
    prepare: (page) =>
      startAsAdminWithRefusal(page, {
        status: 403,
        code: "admin_session_expired",
      }),
    readyElement: (page) => page.locator("main [data-slot='alert']"),
  },
];

const focusCases: FocusCase[] = [
  {
    name: "focus_button",
    focusedElement: (page) => page.locator("button[type='submit']"),
  },
  {
    name: "focus_input",
    focusedElement: (page) => page.locator("#login-email"),
  },
  {
    name: "focus_invalid_input",
    act: async (page) => {
      await submitWithEnter(page.locator("#login-email"));
      await expect(page.locator("#login-email")).toHaveAttribute(
        "aria-invalid",
        "true",
      );
    },
    focusedElement: (page) => page.locator("#login-email"),
  },
  {
    name: "focus_link",
    focusedElement: (page) => page.locator("main a[href='/reset-password']"),
  },
];

/**
 * Open a screen at each width and compare it with its baselines. Soft
 * asserts: one changed width does not hide the others.
 *
 * @param page - The Playwright page.
 * @param baseUrl - The base URL of the tests.
 * @param visualCase - The screen.
 * @param theme - The stored theme choice.
 * @param locale - The UI language.
 * @param widths - The window widths in CSS pixels.
 */
async function expectScreenMatchesBaselines(
  page: Page,
  baseUrl: string,
  visualCase: VisualCase,
  theme: (typeof themes)[number],
  locale: EndToEndLocale,
  widths: number[],
): Promise<void> {
  await stopBrowserClock(page);
  await storeThemeChoiceBeforeEveryLoad(page, theme);
  await setVisualLocaleCookie(page, locale, baseUrl);
  await visualCase.prepare?.(page);
  for (const width of widths) {
    await openPageAtWidth(page, visualCase.path, width);
    await visualCase.act?.(page);
    await waitForStablePage(
      page,
      visualCase.readyElement(page),
      visualCase.holdsRequest !== true,
    );
    await expect
      .soft(page)
      .toHaveScreenshot(`${visualCase.name}-${theme}-${locale}-${width}.png`, {
        fullPage: true,
      });
  }
}

for (const visualCase of pageCases) {
  for (const theme of themes) {
    for (const locale of locales) {
      test(`test_${visualCase.name}_page_matches_baselines_${theme}_${locale}`, async ({
        page,
        baseURL,
      }) => {
        await expectScreenMatchesBaselines(
          page,
          String(baseURL),
          visualCase,
          theme,
          locale,
          pageWidths,
        );
      });
    }
  }
}

for (const visualCase of stateCases) {
  for (const theme of themes) {
    for (const locale of locales) {
      test(`test_${visualCase.name}_state_matches_baselines_${theme}_${locale}`, async ({
        page,
        baseURL,
      }) => {
        await expectScreenMatchesBaselines(
          page,
          String(baseURL),
          visualCase,
          theme,
          locale,
          stateWidths,
        );
      });
    }
  }
}

for (const theme of themes) {
  test(`test_focus_states_match_baselines_${theme}`, async ({ page, baseURL }) => {
    await stopBrowserClock(page);
    await storeThemeChoiceBeforeEveryLoad(page, theme);
    await setVisualLocaleCookie(page, "en", String(baseURL));
    for (const focusCase of focusCases) {
      await openPageAtWidth(page, "/login", 1440);
      await focusCase.act?.(page);
      const focusedElement = focusCase.focusedElement(page);
      await focusedElement.focus();
      await waitForStablePage(page, focusedElement, true);
      const isFocusVisible = await focusedElement.evaluate((element) =>
        element.matches(":focus-visible"),
      );
      expect(isFocusVisible).toBe(true);
      const elementBox = await focusedElement.boundingBox();
      expect(elementBox).not.toBeNull();
      const box = elementBox as NonNullable<typeof elementBox>;
      await expect.soft(page).toHaveScreenshot(`${focusCase.name}-${theme}.png`, {
        clip: {
          x: box.x - focusClipMargin,
          y: box.y - focusClipMargin,
          width: box.width + 2 * focusClipMargin,
          height: box.height + 2 * focusClipMargin,
        },
      });
    }
  });
}
