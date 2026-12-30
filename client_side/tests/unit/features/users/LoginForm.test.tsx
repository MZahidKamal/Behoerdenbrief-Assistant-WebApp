/**
 * Component tests for the login form (SCREENS S-03, §1.1; SECURITY §4.1;
 * UI_DESIGN §11). The form reads its texts with next-intl and logs in
 * with TanStack Query, so each test renders it inside both providers with
 * the real message files. The Supabase auth client, the API client and
 * the App Router are fakes, so no network call is made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { linkClassName } from "@/components/ui/button";
import { LoginForm } from "@/features/users/components/LoginForm";
import type { SupportedLocale } from "@/i18n/locale-settings";
import { ApiError } from "@/lib/api/client";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";
import { createSessionStorage } from "@/lib/session-storage";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildOwnAccount } from "@/tests/support/own-account";
import { submitInBrowserOrder } from "@/tests/support/submit-in-browser-order";

// The mocks are created before vi.mock runs, so the factories can use them.
const {
  fakeApiClient,
  fakeLoginState,
  fakeRouter,
  replaceLocationMock,
  signInWithPasswordMock,
  signOutMock,
} = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  fakeLoginState: { status: "unauthenticated" as AuthSessionStatus },
  fakeRouter: { replace: vi.fn(), push: vi.fn() },
  replaceLocationMock: vi.fn(),
  signInWithPasswordMock: vi.fn(),
  signOutMock: vi.fn(),
}));

// jsdom cannot load a new page.
vi.mock("@/lib/browser-navigation", () => ({
  replaceLocation: replaceLocationMock,
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({
    signInWithPassword: signInWithPasswordMock,
    signOut: signOutMock,
  }),
}));

// The login status; the 2FA code step has its own test file.
vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => fakeLoginState,
}));

vi.mock("next/navigation", () => ({
  useRouter: () => fakeRouter,
}));

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// Short names for the English texts the tests look for.
const loginTexts = englishMessages.login;
const fieldErrorTexts = englishMessages.fieldErrors;
const errorTexts = englishMessages.errors;

// Invented login data.
const testEmail = "rahim@example.com";
const testPassword = "a-long-passphrase-2026";
const testAccessToken = "invented-access-token";

/**
 * Let the fake Supabase accept the login.
 *
 * @param factors - The 2FA factors of the user.
 */
function acceptLogin(factors: { status: "verified" | "unverified" }[]) {
  const user = { id: "user-id", factors };
  signInWithPasswordMock.mockResolvedValue({
    data: { user, session: { access_token: testAccessToken, user } },
    error: null,
  });
}

/**
 * Let the fake Supabase refuse the login.
 *
 * @param status - The HTTP status of the Supabase answer.
 * @param code - The Supabase error code.
 */
function refuseLogin(status: number | undefined, code: string) {
  signInWithPasswordMock.mockResolvedValue({
    data: { user: null, session: null },
    error: { status, code, message: "Supabase message" },
  });
}

/**
 * Build an ApiError of `GET /api/v1/me`.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @returns The error.
 */
function buildOwnAccountError(status: number, code: string): ApiError {
  return new ApiError({
    status,
    code,
    title: "Request failed",
    detail: null,
    instance: "/api/v1/me",
    fieldErrors: [],
  });
}

/**
 * Render the login form.
 *
 * @param locale - The UI language; English by default.
 * @returns A function that changes the login status and renders again.
 */
function renderLoginForm(locale: SupportedLocale = "en") {
  const queryClient = new QueryClient();
  const buildElement = () => (
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <LoginForm />
      </QueryClientProvider>
    </NextIntlClientProvider>
  );
  const { rerender } = render(buildElement());

  function changeLoginStatus(nextStatus: AuthSessionStatus) {
    fakeLoginState.status = nextStatus;
    // A new element, so React renders again with the changed status.
    rerender(buildElement());
  }

  return { changeLoginStatus };
}

/**
 * Give the field with the given label; a missing field fails the assert.
 *
 * @param labelText - The visible label of the field.
 * @returns The input element.
 */
function getField(labelText: string): HTMLInputElement {
  const field = screen.queryByLabelText(labelText);
  expect(field).not.toBeNull();
  return field as HTMLInputElement;
}

/**
 * Give the link with the given name; a missing link fails the assert.
 *
 * @param linkName - The accessible name of the link.
 * @returns The link element.
 */
function getLink(linkName: string): HTMLAnchorElement {
  const link = screen.queryByRole("link", { name: linkName });
  expect(link).not.toBeNull();
  return link as HTMLAnchorElement;
}

/**
 * Give the button with the given name; a missing button fails the assert.
 *
 * @param buttonName - The accessible name of the button.
 * @returns The button element.
 */
function getButton(buttonName: string): HTMLButtonElement {
  const button = screen.queryByRole("button", { name: buttonName });
  expect(button).not.toBeNull();
  return button as HTMLButtonElement;
}

/**
 * Type the email and the password.
 *
 * @param email - The email to type.
 * @param password - The password to type.
 */
function fillForm(email = testEmail, password = testPassword) {
  fireEvent.change(getField(loginTexts.emailLabel), {
    target: { value: email },
  });
  fireEvent.change(getField(loginTexts.passwordLabel), {
    target: { value: password },
  });
}

/** Press the submit button. */
function submitForm() {
  fireEvent.click(getButton(loginTexts.submit));
}

/**
 * Wait until a text shows; it fails on its own assert.
 *
 * @param text - The visible text.
 */
async function waitForText(text: string): Promise<void> {
  await waitFor(() => expect(screen.queryByText(text)).not.toBeNull());
}

/**
 * Give the alert that holds the given title; it fails on its own assert.
 *
 * @param titleText - The visible title of the alert.
 * @returns The alert element.
 */
function getAlert(titleText: string): HTMLElement {
  const alertTitle = screen.queryByText(titleText);
  expect(alertTitle).not.toBeNull();
  const alertElement = (alertTitle as HTMLElement).closest<HTMLElement>(
    '[data-slot="alert"]',
  );
  expect(alertElement).not.toBeNull();
  return alertElement as HTMLElement;
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  fakeRouter.replace.mockReset();
  fakeRouter.push.mockReset();
  signInWithPasswordMock.mockReset();
  signOutMock.mockReset();
  signOutMock.mockResolvedValue({ error: null });
  fakeLoginState.status = "unauthenticated";
  replaceLocationMock.mockReset();
  // A user without 2FA: the login is finished at level `aal1`.
  acceptLogin([]);
  fakeApiClient.requestApi.mockResolvedValue(buildOwnAccount());
  window.history.replaceState(null, "", "/login");
});

describe("LoginForm", () => {
  it("test_render_login_form_uses_44px_lg_submit_button", () => {
    // Act
    renderLoginForm();

    // Assert: the full-width main button of an auth page is size lg
    // (Design System v2.1 spec.md §3.5).
    const submitButton = document.querySelector("button[type='submit']");
    expect(Array.from(submitButton?.classList ?? [])).toContain("min-h-11");
  });

  it("test_render_login_form_shows_fields_and_help_links", () => {
    // Act
    renderLoginForm();

    // Assert
    expect(
      screen.queryByRole("heading", { name: loginTexts.title }),
    ).not.toBeNull();
    const emailField = getField(loginTexts.emailLabel);
    expect(emailField.getAttribute("type")).toBe("email");
    expect(emailField.getAttribute("autocomplete")).toBe("email");
    const passwordField = getField(loginTexts.passwordLabel);
    expect(passwordField.getAttribute("type")).toBe("password");
    expect(passwordField.getAttribute("autocomplete")).toBe("current-password");
    expect(getLink(loginTexts.forgotPasswordLink).getAttribute("href")).toBe(
      "/reset-password",
    );
    expect(getLink(loginTexts.registerLink).getAttribute("href")).toBe(
      "/register",
    );
    expect(getLink(loginTexts.verifyEmailLink).getAttribute("href")).toBe(
      "/verify-code",
    );
    expect(screen.queryByText(loginTexts.registerPrompt)).not.toBeNull();
  });

  it("test_render_login_form_in_bengali_shows_bengali_title", () => {
    // Act
    renderLoginForm("bn");

    // Assert
    expect(
      screen.queryByRole("heading", { name: bengaliMessages.login.title }),
    ).not.toBeNull();
  });

  it("test_render_login_form_wraps_last_title_word_in_em", () => {
    // Act
    renderLoginForm();

    // Assert: "in" is the accent word; the heading stays one text
    // (DESIGN_HANDOFF §5 "Rules to come").
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.textContent).toBe(loginTexts.title);
    const accentElements = heading.querySelectorAll("em");
    expect(accentElements).toHaveLength(1);
    expect(accentElements[0].textContent).toBe("in");
    expect(Array.from(accentElements[0].classList)).toContain("accent-word");
  });

  it("test_render_login_form_show_password_button_controls_the_input", () => {
    // Act
    renderLoginForm();

    // Assert: the button names its input; its label says the action, so
    // there is no aria-pressed (S-03 v2.1 spec.md §2).
    const showPasswordButton = screen.getByRole("button", {
      name: loginTexts.showPassword,
    });
    expect(showPasswordButton.getAttribute("aria-controls")).toBe(
      getField(loginTexts.passwordLabel).id,
    );
    expect(showPasswordButton.hasAttribute("aria-pressed")).toBe(false);
  });

  it("test_render_login_form_show_password_button_is_32px_and_44px_on_touch", () => {
    // Act
    renderLoginForm();

    // Assert
    const showPasswordButton = screen.getByRole("button", {
      name: loginTexts.showPassword,
    });
    expect(Array.from(showPasswordButton.classList)).toEqual(
      expect.arrayContaining(["size-8", "pointer-coarse:size-11"]),
    );
  });

  it("test_render_login_form_submit_button_has_the_light_sweep", () => {
    // Act
    renderLoginForm();

    // Assert: the sweep of S-03 v2.1 design.html `btn-sweep`.
    const submitButton = document.querySelector("button[type='submit']");
    expect(Array.from(submitButton?.classList ?? [])).toContain("btn-sweep");
  });

  it("test_render_login_form_help_links_are_touch_targets", () => {
    // Act
    renderLoginForm();

    // Assert: at least 44px high on touch screens (spec.md §2).
    for (const helpLinkText of [
      loginTexts.forgotPasswordLink,
      loginTexts.registerLink,
      loginTexts.verifyEmailLink,
    ]) {
      expect(Array.from(getLink(helpLinkText).classList)).toContain(
        "tap-target",
      );
    }
  });

  it("test_submit_empty_form_shows_error_summary_with_focus", async () => {
    // Arrange
    renderLoginForm();

    // Act
    submitForm();

    // Assert
    await waitForText(loginTexts.errorSummaryTitle);
    const errorSummary = getAlert(loginTexts.errorSummaryTitle);
    await waitFor(() => expect(document.activeElement).toBe(errorSummary));
    expect(
      screen.queryByText(
        `${loginTexts.emailLabel}: ${fieldErrorTexts.required}`,
      ),
    ).not.toBeNull();
    expect(
      screen.queryByText(
        `${loginTexts.passwordLabel}: ${fieldErrorTexts.required}`,
      ),
    ).not.toBeNull();
    const emailField = getField(loginTexts.emailLabel);
    expect(emailField.getAttribute("aria-invalid")).toBe("true");
    expect(emailField.getAttribute("aria-describedby")).toBe(
      "login-email-error",
    );
    const passwordField = getField(loginTexts.passwordLabel);
    expect(passwordField.getAttribute("aria-invalid")).toBe("true");
    expect(passwordField.getAttribute("aria-describedby")).toBe(
      "login-password-error",
    );
    expect(signInWithPasswordMock).not.toHaveBeenCalled();
  });

  it("test_first_failed_submit_focuses_summary_in_browser_order", async () => {
    // Arrange
    renderLoginForm();

    // Act: the browser order sends the errors one render after onInvalid.
    await submitInBrowserOrder(getButton(loginTexts.submit));

    // Assert: one check without retry, so the render order counts.
    const errorSummary = getAlert(loginTexts.errorSummaryTitle);
    expect(document.activeElement).toBe(errorSummary);
  });

  it("test_typing_after_failed_submit_keeps_focus_in_the_field", async () => {
    // Arrange: a failed submit moved the focus to the summary.
    renderLoginForm();
    submitForm();
    await waitForText(loginTexts.errorSummaryTitle);
    const errorSummary = getAlert(loginTexts.errorSummaryTitle);
    await waitFor(() => expect(document.activeElement).toBe(errorSummary));
    const emailField = getField(loginTexts.emailLabel);
    emailField.focus();

    // Act: a valid email removes one error from the summary.
    fireEvent.change(emailField, { target: { value: testEmail } });

    // Assert: the focus stays in the field the user types in.
    await waitFor(() =>
      expect(
        screen.queryByText(
          `${loginTexts.emailLabel}: ${fieldErrorTexts.required}`,
        ),
      ).toBeNull(),
    );
    expect(document.activeElement).toBe(emailField);
  });

  it("test_submit_invalid_email_shows_format_error_at_email_field", async () => {
    // Arrange
    renderLoginForm();
    fillForm("rahim-at-example.com");

    // Act
    submitForm();

    // Assert
    await waitForText(
      `${loginTexts.emailLabel}: ${fieldErrorTexts.invalid_format}`,
    );
    const passwordField = getField(loginTexts.passwordLabel);
    expect(passwordField.getAttribute("aria-invalid")).toBeNull();
    expect(passwordField.getAttribute("aria-describedby")).toBeNull();
    expect(signInWithPasswordMock).not.toHaveBeenCalled();
  });

  it("test_submit_valid_form_sends_trimmed_email_and_password", async () => {
    // Arrange
    renderLoginForm();
    fillForm(`  ${testEmail}  `, ` ${testPassword} `);

    // Act
    submitForm();

    // Assert: the email is trimmed, the password is sent as typed.
    await waitFor(() =>
      expect(signInWithPasswordMock).toHaveBeenCalledWith({
        email: testEmail,
        password: ` ${testPassword} `,
      }),
    );
  });

  it("test_click_password_toggle_shows_and_hides_password", () => {
    // Arrange
    renderLoginForm();
    const passwordField = getField(loginTexts.passwordLabel);

    // Act and Assert
    fireEvent.click(getButton(loginTexts.showPassword));
    expect(passwordField.getAttribute("type")).toBe("text");
    fireEvent.click(getButton(loginTexts.hidePassword));
    expect(passwordField.getAttribute("type")).toBe("password");
    expect(
      screen.queryByRole("button", { name: loginTexts.showPassword }),
    ).not.toBeNull();
  });

  it.each([
    [400, "invalid_credentials"],
    [400, "email_not_confirmed"],
    [400, "user_banned"],
    [422, "validation_failed"],
  ])(
    "test_login_refusal_shows_one_general_message %s %s",
    async (status, code) => {
      // Arrange
      refuseLogin(status, code);
      renderLoginForm();
      fillForm();

      // Act
      submitForm();

      // Assert
      await waitForText(loginTexts.invalidLoginText);
      expect(screen.queryByText(loginTexts.apiErrorTitle)).not.toBeNull();
      expect(screen.queryByText(loginTexts.accountDeletedTitle)).toBeNull();
      expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
      expect(fakeRouter.replace).not.toHaveBeenCalled();
    },
  );

  it("test_rate_limited_login_shows_rate_limit_text", async () => {
    // Arrange
    refuseLogin(429, "over_request_rate_limit");
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert
    await waitForText(errorTexts.rate_limited);
    expect(screen.queryByText(loginTexts.invalidLoginText)).toBeNull();
  });

  it.each([
    [0, errorTexts.network_error],
    [500, errorTexts.service_unavailable],
    [undefined, errorTexts.service_unavailable],
  ])(
    "test_unreachable_login_service_shows_error_text %s",
    async (status, expectedText) => {
      // Arrange
      refuseLogin(status, "unexpected_failure");
      renderLoginForm();
      fillForm();

      // Act
      submitForm();

      // Assert
      await waitForText(expectedText);
      expect(screen.queryByText(loginTexts.invalidLoginText)).toBeNull();
    },
  );

  it("test_login_success_reads_own_account_with_access_token", async () => {
    // Arrange
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() =>
      expect(fakeApiClient.requestApi).toHaveBeenCalledWith("/api/v1/me", {
        method: "GET",
        accessToken: testAccessToken,
      }),
    );
    expect(signOutMock).not.toHaveBeenCalled();
  });

  it("test_login_with_2fa_waits_for_code_without_reading_own_account", async () => {
    // Arrange: the user has 2FA, so the password gives level aal1 only.
    acceptLogin([{ status: "verified" }]);
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert: the code step, not this form, finishes the login.
    await waitFor(() => {
      expect(signInWithPasswordMock).toHaveBeenCalledTimes(1);
      expect(getButton(loginTexts.submit).getAttribute("aria-busy")).toBeNull();
    });
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
    expect(fakeRouter.replace).not.toHaveBeenCalled();
    expect(signOutMock).not.toHaveBeenCalled();
  });

  it("test_login_form_shows_2fa_code_step_when_code_is_missing", () => {
    // Arrange: for example a reload during the code step.
    fakeLoginState.status = "second_factor_required";

    // Act
    renderLoginForm();

    // Assert
    expect(
      screen.getByRole("heading", { name: loginTexts.secondFactorTitle }),
    ).not.toBeNull();
    expect(screen.queryByLabelText(loginTexts.emailLabel)).toBeNull();
  });

  it("test_login_form_shows_2fa_code_step_when_password_was_right", () => {
    // Arrange
    const { changeLoginStatus } = renderLoginForm();

    // Act: the login of a user with 2FA fires its auth event.
    changeLoginStatus("second_factor_required");

    // Assert
    expect(
      screen.getByRole("heading", { name: loginTexts.secondFactorTitle }),
    ).not.toBeNull();
  });

  it("test_login_form_cancel_in_2fa_code_step_shows_password_form", async () => {
    // Arrange: like Supabase, the sign-out ends the waiting login.
    fakeLoginState.status = "second_factor_required";
    signOutMock.mockImplementation(async () => {
      fakeLoginState.status = "unauthenticated";
      return { error: null };
    });
    renderLoginForm();

    // Act
    fireEvent.click(getButton(loginTexts.secondFactorCancel));

    // Assert
    await waitFor(() => {
      expect(screen.queryByLabelText(loginTexts.emailLabel)).not.toBeNull();
    });
    expect(signOutMock).toHaveBeenCalledExactlyOnceWith({ scope: "local" });
    expect(
      screen.queryByRole("heading", { name: loginTexts.secondFactorTitle }),
    ).toBeNull();
  });

  it("test_cancel_loads_the_page_again_while_the_old_logout_still_runs", async () => {
    // Arrange: Supabase waits for a token refresh without an answer. Its
    // logout could later end the next login of this page.
    vi.useFakeTimers();
    const oldLogout = Promise.withResolvers<{ error: null }>();
    signOutMock.mockReturnValue(oldLogout.promise);
    createSessionStorage("invented-session-key");
    window.localStorage.setItem("invented-session-key", "invented");
    fakeLoginState.status = "second_factor_required";
    renderLoginForm();

    // Act
    fireEvent.click(getButton(loginTexts.secondFactorCancel));
    await act(() => vi.advanceTimersByTimeAsync(3000));

    // Assert
    const { calls } = replaceLocationMock.mock;
    oldLogout.resolve({ error: null });
    await act(() => vi.advanceTimersByTimeAsync(0));
    vi.useRealTimers();
    expect(calls).toEqual([["/login"]]);
    expect(window.localStorage.getItem("invented-session-key")).toBeNull();
  });

  it("test_login_that_was_cut_off_is_no_wrong_password", async () => {
    // Arrange: auth-js gives status 0 for a request without an answer.
    refuseLogin(0, "invented_code");
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert
    await waitForText(errorTexts.network_error);
    expect(screen.queryByText(loginTexts.invalidLoginText)).toBeNull();
    expect(getButton(loginTexts.submit).getAttribute("aria-busy")).toBeNull();
  });

  // Supabase then reports the login only after the old refresh (T-467).
  it.each([
    ["without_2fa", [], "/letters?page=2"],
    ["with_2fa", [{ status: "verified" as const }], "/login?next=/letters%3Fpage%3D2"],
  ])(
    "test_login_beside_an_old_session_loads_a_new_page %s",
    async (_caseName, factors, expectedPath) => {
      // Arrange
      window.history.replaceState(null, "", "/login?next=/letters%3Fpage%3D2");
      fakeLoginState.status = "session_unavailable";
      acceptLogin(factors);
      renderLoginForm();
      fillForm();

      // Act
      submitForm();

      // Assert
      await waitFor(() => {
        expect(replaceLocationMock).toHaveBeenCalledExactlyOnceWith(
          expectedPath,
        );
      });
      expect(fakeRouter.replace).not.toHaveBeenCalled();
    },
  );

  it("test_login_success_without_next_goes_to_dashboard", async () => {
    // Arrange
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() =>
      expect(fakeRouter.replace).toHaveBeenCalledWith("/dashboard"),
    );
    expect(fakeRouter.push).not.toHaveBeenCalled();
  });

  it("test_login_success_with_safe_next_goes_to_next_path", async () => {
    // Arrange
    window.history.replaceState(
      null,
      "",
      `/login?next=${encodeURIComponent("/letters?page=2")}`,
    );
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() =>
      expect(fakeRouter.replace).toHaveBeenCalledWith("/letters?page=2"),
    );
  });

  it.each([
    "//evil.example",
    "https://evil.example/x",
    "/\\evil.example",
    "javascript:alert(1)",
  ])(
    "test_login_success_with_unsafe_next_goes_to_dashboard %s",
    async (nextValue) => {
      // Arrange
      window.history.replaceState(
        null,
        "",
        `/login?next=${encodeURIComponent(nextValue)}`,
      );
      renderLoginForm();
      fillForm();

      // Act
      submitForm();

      // Assert
      await waitFor(() =>
        expect(fakeRouter.replace).toHaveBeenCalledWith("/dashboard"),
      );
    },
  );

  it("test_incomplete_profile_goes_to_complete_profile_before_next", async () => {
    // Arrange
    fakeApiClient.requestApi.mockResolvedValue(
      buildOwnAccount("verified", false),
    );
    window.history.replaceState(null, "", "/login?next=%2Fletters");
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() =>
      expect(fakeRouter.replace).toHaveBeenCalledWith("/complete-profile"),
    );
  });

  it("test_account_deleted_signs_out_and_shows_reactivate_link", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildOwnAccountError(403, "account_deleted"),
    );
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert
    await waitForText(loginTexts.accountDeletedTitle);
    const accountDeletedAlert = getAlert(loginTexts.accountDeletedTitle);
    await waitFor(() =>
      expect(document.activeElement).toBe(accountDeletedAlert),
    );
    expect(screen.queryByText(loginTexts.accountDeletedText)).not.toBeNull();
    expect(getLink(loginTexts.reactivateAccountLink).getAttribute("href")).toBe(
      "/reactivate",
    );
    expect(signOutMock).toHaveBeenCalledWith({ scope: "local" });
    expect(screen.queryByText(loginTexts.apiErrorTitle)).toBeNull();
    expect(fakeRouter.replace).not.toHaveBeenCalled();
  });

  it("test_own_account_error_signs_out_and_shows_error_text", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildOwnAccountError(503, "service_unavailable"),
    );
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert
    await waitForText(errorTexts.service_unavailable);
    expect(screen.queryByText(loginTexts.apiErrorTitle)).not.toBeNull();
    expect(signOutMock).toHaveBeenCalledWith({ scope: "local" });
    expect(screen.queryByText(loginTexts.accountDeletedTitle)).toBeNull();
    expect(fakeRouter.replace).not.toHaveBeenCalled();
  });

  it("test_submit_button_is_busy_while_login_runs", async () => {
    // Arrange: the login never answers.
    signInWithPasswordMock.mockReturnValue(new Promise(() => {}));
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() =>
      expect(getButton(loginTexts.submit).getAttribute("aria-busy")).toBe(
        "true",
      ),
    );
  });

  it("test_submit_button_shows_arrow_icon_after_text_when_idle", () => {
    // Act
    renderLoginForm();

    // Assert: the arrow comes last, after the text (S-03 spec.md §3.2).
    const lastButtonElement = getButton(loginTexts.submit).lastElementChild;
    expect(lastButtonElement?.getAttribute("data-icon")).toBe("inline-end");
    expect(lastButtonElement?.getAttribute("aria-hidden")).toBe("true");
  });

  it("test_busy_submit_button_hides_arrow_and_shows_spinner_last", async () => {
    // Arrange: the login never answers.
    signInWithPasswordMock.mockReturnValue(new Promise(() => {}));
    renderLoginForm();
    fillForm();

    // Act
    submitForm();

    // Assert: only the spinner shows, after the text (MEMORY D-247).
    await waitFor(() =>
      expect(getButton(loginTexts.submit).getAttribute("aria-busy")).toBe(
        "true",
      ),
    );
    const submitButton = getButton(loginTexts.submit);
    expect(submitButton.querySelector("[data-icon='inline-end']")).toBeNull();
    expect(
      submitButton.lastElementChild?.classList.contains("animate-spin"),
    ).toBe(true);
  });

  it("test_new_submit_hides_previous_login_error", async () => {
    // Arrange: the first login is refused.
    refuseLogin(400, "invalid_credentials");
    renderLoginForm();
    fillForm();
    submitForm();
    await waitForText(loginTexts.invalidLoginText);
    // The second login never answers.
    signInWithPasswordMock.mockReturnValue(new Promise(() => {}));

    // Act
    submitForm();

    // Assert
    await waitFor(() =>
      expect(screen.queryByText(loginTexts.invalidLoginText)).toBeNull(),
    );
    expect(signInWithPasswordMock).toHaveBeenCalledTimes(2);
  });

  it("test_login_form_shows_session_ended_info_when_reason_is_session_ended", () => {
    // Arrange: ExpiredSessionHandler sent the browser here.
    window.history.replaceState(
      null,
      "",
      "/login?next=%2Fletters&reason=session_ended",
    );

    // Act
    renderLoginForm();

    // Assert: the info shows and takes the focus.
    const sessionEndedAlert = getAlert(loginTexts.sessionEndedTitle);
    expect(sessionEndedAlert.textContent).toContain(loginTexts.sessionEndedText);
    expect(document.activeElement).toBe(sessionEndedAlert);
  });

  it("test_login_form_shows_unconfirmed_change_info_with_focus", () => {
    window.history.replaceState(null, "", "/login?reason=change_unconfirmed");

    renderLoginForm();

    const infoAlert = getAlert(loginTexts.changeUnconfirmedText);
    expect(infoAlert.textContent).toContain(loginTexts.sessionEndedTitle);
    expect(infoAlert.textContent).not.toContain(loginTexts.sessionEndedText);
    expect(document.activeElement).toBe(infoAlert);
  });

  it("test_unconfirmed_change_info_stays_with_focus_above_the_code_step", () => {
    // The session is there and only its 2FA code is missing. The page knows
    // this a moment after the first render.
    window.history.replaceState(null, "", "/login?reason=change_unconfirmed");
    const { changeLoginStatus } = renderLoginForm();

    changeLoginStatus("second_factor_required");

    getField(loginTexts.secondFactorCodeLabel);
    const infoAlert = getAlert(loginTexts.changeUnconfirmedText);
    expect(document.activeElement).toBe(infoAlert);
  });

  it("test_unconfirmed_change_info_is_gone_in_the_code_step_after_a_login", async () => {
    // The user has read it on the way to the password.
    window.history.replaceState(null, "", "/login?reason=change_unconfirmed");
    const { changeLoginStatus } = renderLoginForm();
    signInWithPasswordMock.mockReturnValue(new Promise(() => undefined));
    fillForm();
    submitForm();
    await waitFor(() => expect(signInWithPasswordMock).toHaveBeenCalledOnce());

    changeLoginStatus("second_factor_required");

    const codeField = getField(loginTexts.secondFactorCodeLabel);
    expect(screen.queryByText(loginTexts.changeUnconfirmedText)).toBeNull();
    expect(document.activeElement).toBe(codeField);
  });

  it("test_login_form_hides_session_ended_info_when_reason_is_missing", () => {
    // Act
    renderLoginForm();

    // Assert
    expect(screen.queryByText(loginTexts.sessionEndedTitle)).toBeNull();
  });

  it("test_login_form_server_render_hides_session_ended_info", () => {
    // Arrange: the server cannot read the query, even when it has a reason.
    window.history.replaceState(null, "", "/login?reason=session_ended");

    // Act
    const serverMarkup = renderToStaticMarkup(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={new QueryClient()}>
          <LoginForm />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert: the form is there, the info is not.
    expect(serverMarkup).toContain(loginTexts.title);
    expect(serverMarkup).not.toContain(loginTexts.sessionEndedTitle);
  });

  it("test_login_form_shows_password_changed_info_with_focus", () => {
    // Arrange: ExpiredSessionHandler sent the browser here after a new
    // password from a reset link.
    window.history.replaceState(null, "", "/login?reason=password_changed");

    // Act
    renderLoginForm();

    // Assert: the info shows and takes the focus.
    const passwordChangedAlert = getAlert(loginTexts.passwordChangedTitle);
    expect(passwordChangedAlert.textContent).toContain(
      loginTexts.passwordChangedText,
    );
    expect(document.activeElement).toBe(passwordChangedAlert);
  });

  it("test_login_form_hides_password_changed_info_for_another_reason", () => {
    // Arrange: the session ended; the password was not changed.
    window.history.replaceState(null, "", "/login?reason=session_ended");

    // Act
    renderLoginForm();

    // Assert
    expect(screen.queryByText(loginTexts.passwordChangedTitle)).toBeNull();
  });

  it("test_reason_account_deleted_shows_account_deleted_info_with_focus", () => {
    // Arrange: ExpiredSessionHandler sent the browser here after a user
    // page got `403 account_deleted`.
    window.history.replaceState(null, "", "/login?reason=account_deleted");

    // Act
    renderLoginForm();

    // Assert: the info with the reactivation link shows and takes the focus.
    const accountDeletedAlert = getAlert(loginTexts.accountDeletedTitle);
    expect(accountDeletedAlert.textContent).toContain(
      loginTexts.accountDeletedText,
    );
    const reactivateLink = screen.queryByRole("link", {
      name: loginTexts.reactivateAccountLink,
    });
    expect(reactivateLink).not.toBeNull();
    expect((reactivateLink as HTMLAnchorElement).getAttribute("href")).toBe(
      "/reactivate",
    );
    expect(document.activeElement).toBe(accountDeletedAlert);
  });

  it.each([
    ["session_ended", loginTexts.sessionEndedTitle],
    ["password_changed", loginTexts.passwordChangedTitle],
    ["account_deleted", loginTexts.accountDeletedTitle],
  ])(
    "test_reason_%s_gives_status_role_to_the_alert",
    (loginReason, alertTitleText) => {
      // Arrange
      window.history.replaceState(null, "", `/login?reason=${loginReason}`);

      // Act
      renderLoginForm();

      // Assert: a focused info or success alert is a status (MEMORY D-316
      // Q1); it takes the focus, but not by Tab.
      const reasonAlert = getAlert(alertTitleText);
      expect(reasonAlert.getAttribute("role")).toBe("status");
      expect(reasonAlert.getAttribute("tabindex")).toBe("-1");
    },
  );

  it("test_wrong_login_keeps_the_focus_on_the_submit_button", async () => {
    // Arrange
    refuseLogin(400, "invalid_credentials");
    renderLoginForm();
    fillForm();
    const submitButton = getButton(loginTexts.submit);
    submitButton.focus();

    // Act
    submitForm();

    // Assert: the error is an alert and moves no focus (MEMORY D-312 P2,
    // D-316 Q2).
    await waitForText(loginTexts.invalidLoginText);
    expect(getAlert(loginTexts.apiErrorTitle).getAttribute("role")).toBe(
      "alert",
    );
    expect(document.activeElement).toBe(submitButton);
  });

  it("test_help_links_use_the_shared_link_class", () => {
    // Act
    renderLoginForm();

    // Assert: the shared link look (MEMORY D-291).
    for (const linkName of [
      loginTexts.forgotPasswordLink,
      loginTexts.registerLink,
      loginTexts.verifyEmailLink,
    ]) {
      expect(
        screen.getByRole("link", { name: linkName }).className.split(" "),
      ).toEqual(expect.arrayContaining(linkClassName.split(" ")));
    }
  });
});
