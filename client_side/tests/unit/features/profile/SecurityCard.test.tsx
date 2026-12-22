/**
 * Component tests for the security card of the profile page (SCREENS
 * S-13, UI_DESIGN §11; SECURITY §4.1): the password change form, the new
 * login with the current password, the save with `POST /me/password`,
 * the status text, the focus and the error handling. The card renders
 * inside the real AuthSessionProvider and ExpiredSessionHandler, so a
 * test can fire the Supabase auth events of the new login and prove that
 * nothing ends the session. The Supabase auth client, the API client and
 * the page load are fakes, so no network call is made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SecurityCard } from "@/features/profile/components/SecurityCard";
import { ownTotpFactorQueryKey } from "@/features/profile/hooks/useOwnTotpFactor";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { SupportedLocale } from "@/i18n/locale-settings";
import { ApiError } from "@/lib/api/client";
import { AuthSessionProvider } from "@/lib/AuthSessionProvider";
import { ExpiredSessionHandler } from "@/lib/ExpiredSessionHandler";
import type { AuthChangeEvent, Session } from "@/lib/supabase";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { expectFieldStructure } from "@/tests/support/field-structure";
import { buildOwnAccountWithAddress } from "@/tests/support/own-account";
import {
  buildFactorList,
  buildTotpFactor,
  testChallengeId,
  testTotpFactorId,
} from "@/tests/support/second-factor";
import { submitInBrowserOrder } from "@/tests/support/submit-in-browser-order";

// The listener type of onAuthStateChange, as the provider passes it.
type AuthStateChangeListener = (
  authChangeEvent: AuthChangeEvent,
  session: Session | null,
) => void;

// The mocks are created before vi.mock runs, so the factories can use them.
const fakes = vi.hoisted(() => ({
  requestApi: vi.fn(),
  onAuthStateChange: vi.fn(),
  getSession: vi.fn(),
  signInWithPassword: vi.fn(),
  signOut: vi.fn(),
  replaceLocation: vi.fn(),
  listFactors: vi.fn(),
  challenge: vi.fn(),
  verify: vi.fn(),
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakes.requestApi,
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({
    onAuthStateChange: fakes.onAuthStateChange,
    getSession: fakes.getSession,
    signInWithPassword: fakes.signInWithPassword,
    signOut: fakes.signOut,
    mfa: {
      listFactors: fakes.listFactors,
      challenge: fakes.challenge,
      verify: fakes.verify,
    },
  }),
}));

// The 2FA settings have their own test file (TwoFactorSettings.test.tsx).
vi.mock("@/features/profile/components/TwoFactorSettings", () => ({
  TwoFactorSettings: () => null,
}));

vi.mock("@/lib/browser-navigation", () => ({
  replaceLocation: fakes.replaceLocation,
}));

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// Short names for the English texts the tests look for.
const profileTexts = englishMessages.profile;
const completeProfileTexts = englishMessages.completeProfile;
const fieldErrorTexts = englishMessages.fieldErrors;
const errorTexts = englishMessages.errors;

// The own account; its email is the one of the new login.
const savedAccount = buildOwnAccountWithAddress();

// The typed passwords.
const typedCurrentPassword = "my-old-secret";
const typedNewPassword = "a-much-longer-new-secret";

// The ids of the field error texts.
const currentPasswordErrorId = "password-change-current-password-error";
const newPasswordErrorId = "password-change-new-password-error";
const repeatErrorId = "password-change-new-password-repeat-error";

// The session before the change, and the session of the new login.
const oldSession = buildSession("old-access-token");
const newSession = buildSession("new-access-token");
// The session after a good 2FA code (level `aal2`).
const secondFactorSession = buildSession("second-factor-access-token");

// The listener the provider registered; set when its effect runs.
let registeredAuthStateChangeListener: AuthStateChangeListener | undefined;

/** The options the hooks pass to the mocked `requestApi`. */
type RequestOptions = { method: string; accessToken?: string; body?: unknown };

/**
 * Build a fake session of the account's user with the given access token.
 *
 * @param accessToken - The access token of the session.
 * @returns The session.
 */
function buildSession(accessToken: string): Session {
  return {
    access_token: accessToken,
    refresh_token: `refresh-token-for-${accessToken}`,
    expires_in: 3600,
    token_type: "bearer",
    user: {
      id: savedAccount.id,
      app_metadata: {},
      user_metadata: {},
      aud: "authenticated",
      created_at: "2026-12-01T00:00:00Z",
    },
  };
}

/**
 * Fire one auth event through the listener the provider registered.
 *
 * @param authChangeEvent - The event.
 * @param session - The session of the event.
 */
function fireAuthEvent(authChangeEvent: AuthChangeEvent, session: Session) {
  registeredAuthStateChangeListener?.(authChangeEvent, session);
}

/**
 * Let the mocked API answer `POST /me/password` with the given result;
 * `GET /me` gives the saved account.
 *
 * @param postResult - Gives the result of each `POST` call.
 */
function answerApiCalls(postResult: () => Promise<void>) {
  fakes.requestApi.mockImplementation(
    async (_path: string, requestOptions: RequestOptions) =>
      requestOptions.method === "POST" ? postResult() : savedAccount,
  );
}

/**
 * Give the path and the options of every `POST` call so far.
 *
 * @returns One entry per call.
 */
function getPostCalls(): Array<[string, RequestOptions]> {
  return (
    fakes.requestApi.mock.calls as Array<[string, RequestOptions]>
  ).filter(([, requestOptions]) => requestOptions.method === "POST");
}

/**
 * Build an ApiError of `POST /api/v1/me/password`.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @returns The error.
 */
function buildPasswordChangeApiError(status: number, code: string): ApiError {
  return new ApiError({
    status,
    code,
    title: "Request failed",
    detail: null,
    instance: "/api/v1/me/password",
    fieldErrors: [],
  });
}

/**
 * Render the card in one UI language inside the session providers, and
 * fire the first session.
 *
 * @param locale - The UI language; English by default.
 * @param isAccountCached - Whether the cache holds the account, as under
 *   UserRouteGuard.
 * @returns The query client, so a test can read the cache.
 */
function renderSecurityCard(
  locale: SupportedLocale = "en",
  isAccountCached = true,
) {
  // No retries, so a failed request shows its error at once.
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  if (isAccountCached) {
    queryClient.setQueryData(ownAccountQueryKey, savedAccount);
  }
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <AuthSessionProvider>
          <ExpiredSessionHandler />
          <SecurityCard />
        </AuthSessionProvider>
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  act(() => {
    fireAuthEvent("INITIAL_SESSION", oldSession);
  });
  return queryClient;
}

/**
 * Give a button by its visible name.
 *
 * @param buttonName - The visible name of the button.
 * @returns The button element.
 */
function getButton(buttonName: string): HTMLButtonElement {
  return screen.getByRole<HTMLButtonElement>("button", { name: buttonName });
}

/**
 * Give the input with the given label.
 *
 * @param labelText - The visible label of the field.
 * @returns The input element.
 */
function getInput(labelText: string): HTMLInputElement {
  return screen.getByLabelText<HTMLInputElement>(labelText);
}

/** Open the form with the "Change password" button. */
function openForm() {
  fireEvent.click(getButton(profileTexts.changePasswordButton));
}

/**
 * Type the three passwords.
 *
 * @param repeatedPassword - The repeat; the new password by default.
 */
function fillForm(repeatedPassword: string = typedNewPassword) {
  fireEvent.change(getInput(profileTexts.currentPasswordLabel), {
    target: { value: typedCurrentPassword },
  });
  fireEvent.change(getInput(profileTexts.newPasswordLabel), {
    target: { value: typedNewPassword },
  });
  fireEvent.change(getInput(profileTexts.passwordRepeatLabel), {
    target: { value: repeatedPassword },
  });
}

/** Open the form, fill it and click Save. */
function submitFilledForm() {
  openForm();
  fillForm();
  fireEvent.click(getButton(profileTexts.savePasswordButton));
}

/**
 * Give the text of the status line of the card.
 *
 * @returns The text; empty when there is no status.
 */
function getStatusText(): string {
  return screen.getByRole("status").textContent ?? "";
}

/**
 * Give the text of an element by its id.
 *
 * @param elementId - The id of the element.
 * @returns The text, or undefined when there is no such element.
 */
function getTextById(elementId: string): string | undefined {
  return document.getElementById(elementId)?.textContent ?? undefined;
}

beforeEach(() => {
  registeredAuthStateChangeListener = undefined;
  fakes.onAuthStateChange.mockReset();
  fakes.onAuthStateChange.mockImplementation(
    (authStateChangeListener: AuthStateChangeListener) => {
      registeredAuthStateChangeListener = authStateChangeListener;
      return { data: { subscription: { unsubscribe: vi.fn() } } };
    },
  );
  fakes.getSession.mockReset();
  fakes.getSession.mockResolvedValue({ data: { session: oldSession } });
  // Like Supabase, the new login fires SIGNED_IN before it answers.
  fakes.signInWithPassword.mockReset();
  fakes.signInWithPassword.mockImplementation(async () => {
    fireAuthEvent("SIGNED_IN", newSession);
    return { data: { user: newSession.user, session: newSession }, error: null };
  });
  fakes.signOut.mockReset();
  fakes.signOut.mockResolvedValue({ error: null });
  fakes.replaceLocation.mockReset();
  fakes.requestApi.mockReset();
  answerApiCalls(async () => undefined);
  // A user without 2FA, unless a test gives a verified factor.
  fakes.listFactors.mockReset();
  fakes.listFactors.mockResolvedValue(buildFactorList([]));
  fakes.challenge.mockReset();
  fakes.challenge.mockResolvedValue({
    data: { id: testChallengeId, type: "totp", expires_at: 0 },
    error: null,
  });
  fakes.verify.mockReset();
  fakes.verify.mockResolvedValue({
    data: { ...secondFactorSession, user: secondFactorSession.user },
    error: null,
  });
});

afterEach(() => {
  cleanup();
  sessionStorage.clear();
});

describe("SecurityCard", () => {
  it("test_security_card_shows_title_text_and_change_password_button", () => {
    // Act
    renderSecurityCard();

    // Assert
    const heading = screen.queryByRole("heading", { level: 2 });
    expect(heading?.textContent).toBe(profileTexts.securityTitle);
    expect(screen.queryByText(profileTexts.securityText)).not.toBeNull();
    expect(getButton(profileTexts.changePasswordButton)).not.toBeNull();
    expect(screen.queryByLabelText(profileTexts.currentPasswordLabel)).toBeNull();
    expect(getStatusText()).toBe("");
  });

  it("test_security_card_shows_bengali_texts", () => {
    // Act
    renderSecurityCard("bn");

    // Assert
    const heading = screen.queryByRole("heading", { level: 2 });
    expect(heading?.textContent).toBe(bengaliMessages.profile.securityTitle);
  });

  it("test_security_card_shows_nothing_while_account_is_unknown", () => {
    // Arrange
    fakes.requestApi.mockReturnValue(new Promise(() => {}));

    // Act
    renderSecurityCard("en", false);

    // Assert
    expect(screen.queryByRole("heading")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("test_security_card_opens_form_with_focus_on_current_password", () => {
    // Arrange
    renderSecurityCard();

    // Act
    openForm();

    // Assert
    const currentPasswordInput = getInput(profileTexts.currentPasswordLabel);
    const newPasswordInput = getInput(profileTexts.newPasswordLabel);
    const repeatInput = getInput(profileTexts.passwordRepeatLabel);
    expect(document.activeElement).toBe(currentPasswordInput);
    expect(currentPasswordInput.type).toBe("password");
    expect(currentPasswordInput.autocomplete).toBe("current-password");
    expect(newPasswordInput.type).toBe("password");
    expect(newPasswordInput.autocomplete).toBe("new-password");
    expect(newPasswordInput.getAttribute("aria-describedby")).toBe(
      "password-change-new-password-hint",
    );
    expect(repeatInput.type).toBe("password");
    expect(repeatInput.autocomplete).toBe("new-password");
    expect(
      screen.queryByRole("button", { name: profileTexts.changePasswordButton }),
    ).toBeNull();
  });

  it("test_security_card_shows_and_hides_one_password", () => {
    // Arrange
    renderSecurityCard();
    openForm();

    // Act
    fireEvent.click(getButton(profileTexts.showCurrentPassword));

    // Assert
    expect(getInput(profileTexts.currentPasswordLabel).type).toBe("text");
    expect(getInput(profileTexts.newPasswordLabel).type).toBe("password");
    fireEvent.click(getButton(profileTexts.hideCurrentPassword));
    expect(getInput(profileTexts.currentPasswordLabel).type).toBe("password");
  });

  it("test_security_card_empty_submit_shows_required_errors_and_summary", async () => {
    // Arrange
    renderSecurityCard();
    openForm();

    // Act
    await submitInBrowserOrder(getButton(profileTexts.savePasswordButton));

    // Assert
    expect(getTextById(currentPasswordErrorId)).toBe(fieldErrorTexts.required);
    expect(getTextById(newPasswordErrorId)).toBe(fieldErrorTexts.required);
    expect(getTextById(repeatErrorId)).toBe(fieldErrorTexts.required);
    expect(document.activeElement?.textContent).toContain(
      completeProfileTexts.errorSummaryTitle,
    );
    expect(fakes.signInWithPassword).not.toHaveBeenCalled();
    // The error, then the hint, under the new password input (spec.md §3.4).
    expectFieldStructure(getInput(profileTexts.newPasswordLabel), {
      errorId: newPasswordErrorId,
      hintId: "password-change-new-password-hint",
    });
  });

  it("test_security_card_shows_different_repeat_at_repeat_field", async () => {
    // Arrange
    renderSecurityCard();
    openForm();
    fillForm("a-much-longer-new-secreT");

    // Act
    await submitInBrowserOrder(getButton(profileTexts.savePasswordButton));

    // Assert
    expect(getTextById(repeatErrorId)).toBe(
      fieldErrorTexts.passwords_do_not_match,
    );
    expect(fakes.signInWithPassword).not.toHaveBeenCalled();
  });

  it("test_security_card_logs_in_again_then_sends_new_password", async () => {
    // Arrange
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.passwordChangedText);
      expect(document.activeElement).toBe(
        getButton(profileTexts.changePasswordButton),
      );
    });
    expect(fakes.signInWithPassword).toHaveBeenCalledExactlyOnceWith({
      email: savedAccount.email,
      password: typedCurrentPassword,
    });
    expect(getPostCalls()).toStrictEqual([
      [
        "/api/v1/me/password",
        {
          method: "POST",
          accessToken: "new-access-token",
          body: { password: typedNewPassword },
        },
      ],
    ]);
    expect(screen.queryByLabelText(profileTexts.currentPasswordLabel)).toBeNull();
    expect(fakes.signOut).not.toHaveBeenCalled();
    expect(fakes.replaceLocation).not.toHaveBeenCalled();
  });

  it("test_security_card_with_2fa_sends_password_with_aal2_token", async () => {
    // Arrange: the user has a verified TOTP factor.
    fakes.listFactors.mockResolvedValue(
      buildFactorList([buildTotpFactor(testTotpFactorId, "verified")]),
    );
    const queryClient = renderSecurityCard();
    await waitFor(() => {
      expect(queryClient.getQueryData(ownTotpFactorQueryKey)).toBe(
        testTotpFactorId,
      );
    });
    openForm();
    fillForm();

    // Act
    fireEvent.change(getInput(profileTexts.twoFactorCodeLabel), {
      target: { value: " 123456 " },
    });
    fireEvent.click(getButton(profileTexts.savePasswordButton));

    // Assert
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.passwordChangedText);
    });
    expect(fakes.challenge).toHaveBeenCalledExactlyOnceWith({
      factorId: testTotpFactorId,
    });
    expect(fakes.verify).toHaveBeenCalledExactlyOnceWith({
      factorId: testTotpFactorId,
      challengeId: testChallengeId,
      code: "123456",
    });
    expect(getPostCalls()).toStrictEqual([
      [
        "/api/v1/me/password",
        {
          method: "POST",
          accessToken: "second-factor-access-token",
          body: { password: typedNewPassword },
        },
      ],
    ]);
  });

  it("test_security_card_with_2fa_shows_wrong_code_at_code_field", async () => {
    // Arrange: the user has a verified factor; Supabase refuses the code.
    fakes.listFactors.mockResolvedValue(
      buildFactorList([buildTotpFactor(testTotpFactorId, "verified")]),
    );
    fakes.verify.mockResolvedValue({
      data: null,
      error: { status: 422, code: "mfa_verification_failed", message: "x" },
    });
    const queryClient = renderSecurityCard();
    await waitFor(() => {
      expect(queryClient.getQueryData(ownTotpFactorQueryKey)).toBe(
        testTotpFactorId,
      );
    });
    openForm();
    fillForm();

    // Act
    fireEvent.change(getInput(profileTexts.twoFactorCodeLabel), {
      target: { value: "654321" },
    });
    fireEvent.click(getButton(profileTexts.savePasswordButton));

    // Assert
    await waitFor(() => {
      expect(
        document.getElementById("password-change-second-factor-code-error")
          ?.textContent,
      ).toBe(fieldErrorTexts.second_factor_code_wrong);
    });
    expect(
      document.getElementById(currentPasswordErrorId)?.textContent,
    ).toBeUndefined();
    expect(getPostCalls()).toStrictEqual([]);
    // The error, then the hint, under the code input (spec.md §3.4).
    expectFieldStructure(getInput(profileTexts.twoFactorCodeLabel), {
      errorId: "password-change-second-factor-code-error",
      hintId: "password-change-second-factor-code-hint",
    });
  });

  it("test_security_card_with_removed_factor_shows_service_text", async () => {
    // Arrange: the factor is removed in another tab while the form is open.
    fakes.listFactors.mockResolvedValue(
      buildFactorList([buildTotpFactor(testTotpFactorId, "verified")]),
    );
    const queryClient = renderSecurityCard();
    await waitFor(() => {
      expect(queryClient.getQueryData(ownTotpFactorQueryKey)).toBe(
        testTotpFactorId,
      );
    });
    openForm();
    fillForm();
    fakes.listFactors.mockResolvedValue(buildFactorList([]));

    // Act
    fireEvent.change(getInput(profileTexts.twoFactorCodeLabel), {
      target: { value: "123456" },
    });
    fireEvent.click(getButton(profileTexts.savePasswordButton));

    // Assert
    expect(await screen.findByText(errorTexts.service_unavailable)).not.toBeNull();
    expect(fakes.challenge).not.toHaveBeenCalled();
    expect(getPostCalls()).toStrictEqual([]);
  });

  it("test_security_card_keeps_form_and_session_on_auth_events", async () => {
    // Arrange: the POST waits until the test answers it.
    let answerPost: () => void = () => {};
    answerApiCalls(
      () =>
        new Promise<void>((resolve) => {
          answerPost = resolve;
        }),
    );
    const queryClient = renderSecurityCard();
    openForm();
    fillForm();
    const newPasswordInput = getInput(profileTexts.newPasswordLabel);
    newPasswordInput.focus();
    fireEvent.click(getButton(profileTexts.savePasswordButton));
    await waitFor(() => {
      expect(getPostCalls()).toHaveLength(1);
    });

    // Act: the new login fired SIGNED_IN; a token refresh follows.
    act(() => {
      fireAuthEvent("TOKEN_REFRESHED", newSession);
    });

    // Assert: during the change, the form, the values and the focus stay.
    expect(getInput(profileTexts.currentPasswordLabel).value).toBe(
      typedCurrentPassword,
    );
    expect(newPasswordInput.value).toBe(typedNewPassword);
    expect(document.activeElement).toBe(newPasswordInput);
    expect(queryClient.getQueryData(ownAccountQueryKey)).toStrictEqual(
      savedAccount,
    );
    expect(getStatusText()).toBe("");

    // Act: the API answers.
    await act(async () => {
      answerPost();
    });

    // Assert: the status shows, the focus is on the button, and the
    // session never ended.
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.passwordChangedText);
      expect(document.activeElement).toBe(
        getButton(profileTexts.changePasswordButton),
      );
    });
    expect(queryClient.getQueryData(ownAccountQueryKey)).toStrictEqual(
      savedAccount,
    );
    expect(fakes.signOut).not.toHaveBeenCalled();
    expect(fakes.replaceLocation).not.toHaveBeenCalled();
  });

  it("test_security_card_shows_wrong_current_password_at_its_field", async () => {
    // Arrange
    fakes.signInWithPassword.mockResolvedValue({
      data: { user: null, session: null },
      error: { status: 400 },
    });
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert
    await waitFor(() => {
      expect(getTextById(currentPasswordErrorId)).toBe(
        fieldErrorTexts.current_password_wrong,
      );
    });
    expect(
      screen.queryByText(
        `${profileTexts.currentPasswordLabel}: ${fieldErrorTexts.current_password_wrong}`,
      ),
    ).not.toBeNull();
    expect(screen.queryByText(profileTexts.passwordErrorTitle)).toBeNull();
    expect(getPostCalls()).toHaveLength(0);
  });

  it("test_security_card_shows_rate_limit_of_the_new_login", async () => {
    // Arrange
    fakes.signInWithPassword.mockResolvedValue({
      data: { user: null, session: null },
      error: { status: 429 },
    });
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(errorTexts.rate_limited)).not.toBeNull();
    });
    expect(screen.queryByText(profileTexts.passwordErrorTitle)).not.toBeNull();
    expect(getTextById(currentPasswordErrorId)).toBeUndefined();
    expect(getPostCalls()).toHaveLength(0);
  });

  it("test_security_card_shows_refused_new_password_at_its_field", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildPasswordChangeApiError(422, "password_rejected");
    });
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert
    await waitFor(() => {
      expect(getTextById(newPasswordErrorId)).toBe(
        fieldErrorTexts.password_rejected,
      );
    });
    expect(getTextById(currentPasswordErrorId)).toBeUndefined();
    expect(screen.queryByText(profileTexts.passwordErrorTitle)).toBeNull();
  });

  it("test_security_card_shows_text_when_new_login_is_too_old", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildPasswordChangeApiError(403, "recent_login_required");
    });
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert
    await waitFor(() => {
      expect(
        screen.queryByText(profileTexts.recentLoginRequiredText),
      ).not.toBeNull();
    });
    expect(screen.queryByText(profileTexts.passwordErrorTitle)).not.toBeNull();
  });

  it("test_security_card_shows_api_error_text_and_keeps_values", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildPasswordChangeApiError(503, "service_unavailable");
    });
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert
    await waitFor(() => {
      expect(
        screen.queryByText(errorTexts.service_unavailable),
      ).not.toBeNull();
    });
    expect(getInput(profileTexts.currentPasswordLabel).value).toBe(
      typedCurrentPassword,
    );
    expect(getInput(profileTexts.newPasswordLabel).value).toBe(typedNewPassword);
  });

  it("test_security_card_shows_general_text_when_login_call_throws", async () => {
    // Arrange
    fakes.signInWithPassword.mockRejectedValue(new Error("Invented failure"));
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(errorTexts.fallback)).not.toBeNull();
    });
    expect(getPostCalls()).toHaveLength(0);
  });

  it("test_security_card_ends_session_without_alert_on_invalid_token", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildPasswordChangeApiError(401, "invalid_token");
    });
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert
    await waitFor(() => {
      expect(fakes.signOut).toHaveBeenCalledExactlyOnceWith({ scope: "local" });
    });
    expect(screen.queryByText(profileTexts.passwordErrorTitle)).toBeNull();
  });

  it("test_security_card_ends_session_without_alert_on_deleted_account", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildPasswordChangeApiError(403, "account_deleted");
    });
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert
    await waitFor(() => {
      expect(fakes.signOut).toHaveBeenCalledExactlyOnceWith({ scope: "local" });
    });
    expect(screen.queryByText(profileTexts.passwordErrorTitle)).toBeNull();
  });

  it("test_security_card_cancel_closes_form_and_focuses_button", () => {
    // Arrange
    renderSecurityCard();
    openForm();
    fillForm();

    // Act
    fireEvent.click(getButton(profileTexts.cancelButton));

    // Assert
    expect(screen.queryByLabelText(profileTexts.currentPasswordLabel)).toBeNull();
    expect(document.activeElement).toBe(
      getButton(profileTexts.changePasswordButton),
    );
    expect(getStatusText()).toBe("");
    expect(fakes.signInWithPassword).not.toHaveBeenCalled();
    openForm();
    expect(getInput(profileTexts.currentPasswordLabel).value).toBe("");
  });

  it("test_security_card_blocks_buttons_while_change_runs", async () => {
    // Arrange
    answerApiCalls(() => new Promise(() => {}));
    renderSecurityCard();
    submitFilledForm();
    await waitFor(() => {
      expect(getPostCalls()).toHaveLength(1);
    });

    // Act
    fireEvent.click(getButton(profileTexts.savePasswordButton));

    // Assert
    expect(getButton(profileTexts.cancelButton).disabled).toBe(true);
    expect(
      getButton(profileTexts.savePasswordButton).getAttribute("aria-busy"),
    ).toBe("true");
    expect(fakes.signInWithPassword).toHaveBeenCalledTimes(1);
  });

  it("test_security_card_hides_change_button_while_form_is_open", () => {
    // Arrange
    renderSecurityCard();
    const changePasswordButton = getButton(profileTexts.changePasswordButton);

    // Act
    openForm();

    // Assert: the same button stays in the page, hidden for everyone.
    expect(document.contains(changePasswordButton)).toBe(true);
    expect(changePasswordButton.closest("[hidden]")).not.toBeNull();
    fireEvent.click(getButton(profileTexts.cancelButton));
    expect(changePasswordButton.closest("[hidden]")).toBeNull();
    expect(document.activeElement).toBe(changePasswordButton);
  });

  it("test_security_card_keeps_one_status_region_while_form_is_open", async () => {
    // Arrange
    renderSecurityCard();
    const statusRegion = screen.getByRole("status");

    // Act
    submitFilledForm();

    // Assert: only its content changes, so a screen reader announces it.
    expect(screen.queryByRole("status")).toBe(statusRegion);
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.passwordChangedText);
    });
    expect(screen.queryByRole("status")).toBe(statusRegion);
    expect(statusRegion.querySelector("svg")?.getAttribute("aria-hidden")).toBe(
      "true",
    );
  });

  it("test_security_card_show_buttons_name_the_field_they_control", () => {
    // Arrange
    renderSecurityCard();

    // Act
    openForm();

    // Assert
    for (const [showText, hideText, fieldLabel] of [
      [
        profileTexts.showCurrentPassword,
        profileTexts.hideCurrentPassword,
        profileTexts.currentPasswordLabel,
      ],
      [
        profileTexts.showNewPassword,
        profileTexts.hideNewPassword,
        profileTexts.newPasswordLabel,
      ],
      [
        profileTexts.showRepeatedPassword,
        profileTexts.hideRepeatedPassword,
        profileTexts.passwordRepeatLabel,
      ],
    ]) {
      const showButton = getButton(showText);
      expect(showButton.getAttribute("aria-controls")).toBe(
        getInput(fieldLabel).id,
      );
      fireEvent.click(showButton);
      expect(showButton.getAttribute("aria-label")).toBe(hideText);
      expect(showButton.hasAttribute("aria-pressed")).toBe(false);
    }
  });

  it("test_security_card_sends_change_after_2fa_turned_off_below", async () => {
    // Arrange: the form opens with the code field; then the user turns 2FA
    // off in the part below it.
    fakes.listFactors.mockResolvedValue(
      buildFactorList([buildTotpFactor(testTotpFactorId, "verified")]),
    );
    const queryClient = renderSecurityCard();
    await waitFor(() => {
      expect(queryClient.getQueryData(ownTotpFactorQueryKey)).toBe(
        testTotpFactorId,
      );
    });
    openForm();
    expect(screen.queryByLabelText(profileTexts.twoFactorCodeLabel)).not.toBeNull();
    act(() => {
      queryClient.setQueryData(ownTotpFactorQueryKey, null);
    });
    await waitFor(() => {
      expect(screen.queryByLabelText(profileTexts.twoFactorCodeLabel)).toBeNull();
    });
    fillForm();

    // Act
    fireEvent.click(getButton(profileTexts.savePasswordButton));

    // Assert
    await waitFor(() => {
      expect(getPostCalls()).toHaveLength(1);
    });
    expect(fakes.challenge).not.toHaveBeenCalled();
  });

  it("test_security_card_checks_code_after_2fa_turned_on_below", async () => {
    // Arrange: the form opens without a code field; then 2FA is turned on.
    const queryClient = renderSecurityCard();
    await waitFor(() => {
      expect(queryClient.getQueryData(ownTotpFactorQueryKey)).toBeNull();
    });
    openForm();
    act(() => {
      queryClient.setQueryData(ownTotpFactorQueryKey, testTotpFactorId);
    });
    await waitFor(() => {
      expect(
        screen.queryByLabelText(profileTexts.twoFactorCodeLabel),
      ).not.toBeNull();
    });
    fillForm();

    // Act
    fireEvent.click(getButton(profileTexts.savePasswordButton));

    // Assert
    await waitFor(() => {
      expect(getTextById("password-change-second-factor-code-error")).toBe(
        fieldErrorTexts.six_digits_required,
      );
    });
    expect(fakes.signInWithPassword).not.toHaveBeenCalled();
    expect(getPostCalls()).toHaveLength(0);
  });

  it("test_security_card_waits_for_2fa_state_and_then_asks_the_code", async () => {
    // Arrange: Supabase Auth has not told yet that 2FA is on.
    let answerFactorList: () => void = () => {};
    fakes.listFactors.mockReturnValue(
      new Promise((resolve) => {
        answerFactorList = () => {
          resolve(buildFactorList([buildTotpFactor(testTotpFactorId, "verified")]));
        };
      }),
    );
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert: the change waits, and no second click starts another one.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(fakes.signInWithPassword).not.toHaveBeenCalled();
    await waitFor(() => {
      expect(
        getButton(profileTexts.savePasswordButton).getAttribute("aria-busy"),
      ).toBe("true");
    });
    expect(getButton(profileTexts.cancelButton).disabled).toBe(true);
    expect(fakes.signInWithPassword).not.toHaveBeenCalled();
    await act(async () => {
      answerFactorList();
    });
    await waitFor(() => {
      expect(getTextById("password-change-second-factor-code-error")).toBe(
        fieldErrorTexts.six_digits_required,
      );
    });
    expect(document.activeElement?.textContent).toContain(
      completeProfileTexts.errorSummaryTitle,
    );
    expect(fakes.signInWithPassword).not.toHaveBeenCalled();

    // Act: with the code the same form is sent, at level aal2.
    fireEvent.change(getInput(profileTexts.twoFactorCodeLabel), {
      target: { value: "123456" },
    });
    fireEvent.click(getButton(profileTexts.savePasswordButton));
    await waitFor(() => {
      expect(getPostCalls()).toHaveLength(1);
    });
    expect(getPostCalls()[0]?.[1].accessToken).toBe("second-factor-access-token");
  });

  it("test_security_card_sends_nothing_while_2fa_state_cannot_load", async () => {
    // Arrange: Supabase Auth cannot read the factors.
    fakes.listFactors.mockResolvedValue({
      data: null,
      error: { status: 500, code: "invented_code", message: "x" },
    });
    renderSecurityCard();

    // Act
    submitFilledForm();

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(errorTexts.service_unavailable)).not.toBeNull();
    });
    expect(fakes.signInWithPassword).not.toHaveBeenCalled();

    // Act: the next Save asks again; 2FA is off, so the change is sent.
    fakes.listFactors.mockResolvedValue(buildFactorList([]));
    fireEvent.click(getButton(profileTexts.savePasswordButton));
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.passwordChangedText);
    });
    expect(getPostCalls()).toHaveLength(1);
  });
});
