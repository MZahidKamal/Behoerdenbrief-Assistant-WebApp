/**
 * E2E tests of the submit button under a field with a blur check (MEMORY
 * K-86): one press near the upper edge of the button sends the form, also
 * while the focused field holds a wrong value. Without
 * keepFieldFocusOnMouseDown the error of the field appears between mouse
 * down and mouse up, moves the button away, and the press is lost. The
 * blur check itself still works when the user leaves the field.
 */
import type { Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import { buildOwnAccountResponse } from "@/tests/e2e/support/mock-api";
import { mockSupabaseRecoveryLinkCheck } from "@/tests/e2e/support/mock-supabase-auth";
import { openPageAtWidth } from "@/tests/e2e/support/page-helpers";
import englishMessages from "@/messages/en.json";

const windowWidth = 1280;

// The distance of the press from the upper edge of the button, in px.
const pressDistanceFromUpperEdge = 8;

// The time between mouse down and mouse up, in milliseconds: long enough
// for a blur error to appear.
const pressDuration = 200;

// A reset link as the reset email builds it (SCREENS S-06).
const resetLinkPath =
  "/reset-password?token_hash=invented-e2e-token-hash&type=recovery";

/** One form, and a field above its submit button with a wrong value. */
type FormCase = {
  formName: string;
  fieldId: string;
  wrongValue: string;
  openForm: (page: Page) => Promise<void>;
};

const formCases: FormCase[] = [
  {
    formName: "login",
    fieldId: "login-email",
    wrongValue: "wrong",
    openForm: (page) => openPageAtWidth(page, "/login", windowWidth),
  },
  {
    formName: "register",
    fieldId: "registration-password",
    wrongValue: "short",
    openForm: (page) => openPageAtWidth(page, "/register", windowWidth),
  },
  {
    formName: "verify_code",
    fieldId: "verification-code",
    wrongValue: "12",
    openForm: (page) => openPageAtWidth(page, "/verify-code", windowWidth),
  },
  {
    formName: "reset_request",
    fieldId: "password-reset-email",
    wrongValue: "wrong",
    openForm: (page) => openPageAtWidth(page, "/reset-password", windowWidth),
  },
  {
    formName: "new_password",
    fieldId: "new-password",
    wrongValue: "short",
    openForm: async (page) => {
      await mockSupabaseRecoveryLinkCheck(page);
      await openPageAtWidth(page, resetLinkPath, windowWidth);
    },
  },
  {
    // A verified account without an address (UserRouteGuard).
    formName: "complete_profile",
    fieldId: "profile-completion-postal-code",
    wrongValue: "12",
    openForm: (page) =>
      openLoggedInPageAtWidth(
        page,
        "/complete-profile",
        windowWidth,
        buildOwnAccountResponse({
          account_status: "verified",
          is_profile_complete: false,
          address: null,
        }),
      ),
  },
];

for (const { formName, fieldId, wrongValue, openForm } of formCases) {
  test(`test_${formName}_submit_works_when_pressed_near_upper_edge`, async ({
    page,
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await openForm(page);
    await page.locator(`#${fieldId}`).fill(wrongValue);
    const submitButton = page.locator("form button[type='submit']");
    const buttonBox = await submitButton.boundingBox();

    await submitButton.click({
      position: {
        x: (buttonBox?.width ?? 0) / 2,
        y: pressDistanceFromUpperEdge,
      },
      delay: pressDuration,
    });

    // Only a submit shows the error summary.
    await expect(
      page.getByRole("alert").filter({
        hasText: englishMessages.completeProfile.errorSummaryTitle,
      }),
    ).toBeFocused();
  });

  test(`test_${formName}_field_is_checked_when_left_with_tab`, async ({
    page,
  }) => {
    await openForm(page);
    await page.locator(`#${fieldId}`).fill(wrongValue);

    await page.keyboard.press("Tab");

    await expect(page.locator(`#${fieldId}-error`)).toBeVisible();
  });

  test(`test_${formName}_field_is_checked_when_clicked_elsewhere`, async ({
    page,
  }) => {
    await openForm(page);
    await page.locator(`#${fieldId}`).fill(wrongValue);

    await page.locator("h1").first().click();

    await expect(page.locator(`#${fieldId}-error`)).toBeVisible();
  });
}
