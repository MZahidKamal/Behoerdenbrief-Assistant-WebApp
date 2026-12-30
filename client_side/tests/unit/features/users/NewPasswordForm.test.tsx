/**
 * Component tests for the new-password form of the password reset
 * (SCREENS S-06; API_DESIGN §2.4, §4.3; UI_DESIGN §11; MEMORY D-236).
 * The API client, the Supabase auth client and the session hook are
 * fakes, so no network call is made; the session-end marks are real.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NewPasswordForm } from "@/features/users/components/NewPasswordForm";
import { ApiError } from "@/lib/api/client";
import { SessionUnavailableError } from "@/lib/fresh-access-token";
import { takePasswordChangedLogout } from "@/lib/session-end";
import englishMessages from "@/messages/en.json";
import { expectFieldStructure } from "@/tests/support/field-structure";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, getAccessTokenMock, signOutMock } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  getAccessTokenMock: vi.fn(),
  signOutMock: vi.fn(),
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({ signOut: signOutMock }),
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: null,
    getAccessToken: getAccessTokenMock,
  }),
}));

// Short names for the English texts the tests look for.
const passwordResetTexts = englishMessages.passwordReset;
const fieldErrorTexts = englishMessages.fieldErrors;
const errorTexts = englishMessages.errors;

// Invented values.
const testPassword = "a-long-passphrase-2026";
const testAccessToken = "invented-access-token";

/**
 * Build an ApiError of `POST /api/v1/me/password`.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @returns The error.
 */
function buildPasswordChangeError(status: number, code: string): ApiError {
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
 * Render the form.
 *
 * @returns The fake callback for a needed new link.
 */
function renderNewPasswordForm() {
  const onNewLinkNeeded = vi.fn();
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={new QueryClient()}>
        <NewPasswordForm onNewLinkNeeded={onNewLinkNeeded} />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return onNewLinkNeeded;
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
 * Type the password and its repeat, then press the submit button.
 *
 * @param password - The new password.
 * @param passwordRepeat - The repeat.
 */
function submitPasswords(password = testPassword, passwordRepeat = password) {
  fireEvent.change(getField(passwordResetTexts.newPasswordLabel), {
    target: { value: password },
  });
  fireEvent.change(getField(passwordResetTexts.passwordRepeatLabel), {
    target: { value: passwordRepeat },
  });
  fireEvent.click(getButton(passwordResetTexts.newPasswordSubmit));
}

/**
 * Wait until a text shows; it fails on its own assert.
 *
 * @param text - The visible text.
 */
async function waitForText(text: string): Promise<void> {
  await waitFor(() => expect(screen.queryByText(text)).not.toBeNull());
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  getAccessTokenMock.mockReset();
  signOutMock.mockReset();
  // The API answers `204` without a body.
  fakeApiClient.requestApi.mockResolvedValue(undefined);
  getAccessTokenMock.mockResolvedValue(testAccessToken);
  signOutMock.mockResolvedValue({ error: null });
  takePasswordChangedLogout();
});

describe("NewPasswordForm", () => {
  it("test_render_new_password_form_uses_44px_lg_submit_button", () => {
    // Act
    renderNewPasswordForm();

    // Assert: the full-width main button of an auth page is size lg
    // (Design System v2.1 spec.md §3.5).
    const submitButton = document.querySelector("button[type='submit']");
    expect(Array.from(submitButton?.classList ?? [])).toContain("min-h-11");
  });

  it("test_new_password_form_sends_the_password_with_the_access_token", async () => {
    // Arrange
    renderNewPasswordForm();

    // Act
    submitPasswords();

    // Assert: only the password goes to the API, never the repeat.
    await waitFor(() =>
      expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1),
    );
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith(
      "/api/v1/me/password",
      {
        method: "POST",
        accessToken: testAccessToken,
        body: { password: testPassword },
      },
    );
  });

  it("test_new_password_form_signs_out_with_scope_local_after_success", async () => {
    // Arrange
    renderNewPasswordForm();

    // Act
    submitPasswords();

    // Assert
    await waitFor(() => expect(signOutMock).toHaveBeenCalledTimes(1));
    expect(signOutMock).toHaveBeenCalledWith({ scope: "local" });
  });

  it("test_new_password_form_marks_the_password_change_before_sign_out", async () => {
    // Arrange: read the mark at the moment of the logout.
    const marksAtLogout: boolean[] = [];
    signOutMock.mockImplementation(async () => {
      marksAtLogout.push(takePasswordChangedLogout());
      return { error: null };
    });
    renderNewPasswordForm();

    // Act
    submitPasswords();

    // Assert
    await waitFor(() => expect(signOutMock).toHaveBeenCalledTimes(1));
    expect(marksAtLogout).toEqual([true]);
  });

  it("test_new_password_form_shows_passwords_do_not_match_at_the_repeat", async () => {
    // Arrange
    renderNewPasswordForm();

    // Act
    submitPasswords(testPassword, `${testPassword}x`);

    // Assert
    await waitForText(fieldErrorTexts.passwords_do_not_match);
    const repeatField = getField(passwordResetTexts.passwordRepeatLabel);
    expect(repeatField.getAttribute("aria-invalid")).toBe("true");
    expect(repeatField.getAttribute("aria-describedby")).toBe(
      "new-password-repeat-error",
    );
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_new_password_form_shows_a_toggle_for_each_password_field", () => {
    // Arrange
    renderNewPasswordForm();
    const passwordField = getField(passwordResetTexts.newPasswordLabel);
    const repeatField = getField(passwordResetTexts.passwordRepeatLabel);

    // Act: show the new password only.
    fireEvent.click(getButton(passwordResetTexts.showNewPassword));

    // Assert
    expect(passwordField.type).toBe("text");
    expect(repeatField.type).toBe("password");
    expect(getButton(passwordResetTexts.hideNewPassword)).not.toBeNull();

    // Act: show the repeat too.
    fireEvent.click(getButton(passwordResetTexts.showRepeatedPassword));

    // Assert
    expect(repeatField.type).toBe("text");
    expect(getButton(passwordResetTexts.hideRepeatedPassword)).not.toBeNull();
  });

  it("test_new_password_form_shows_password_rejected_at_the_password_field", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildPasswordChangeError(422, "password_rejected"),
    );
    renderNewPasswordForm();

    // Act
    submitPasswords();

    // Assert: the error is at the field and in the summary, not in an
    // extra alert; nothing is logged out.
    await waitForText(passwordResetTexts.errorSummaryTitle);
    const passwordField = getField(passwordResetTexts.newPasswordLabel);
    expect(passwordField.getAttribute("aria-invalid")).toBe("true");
    // Input, then the error and the hint (Design System v2.1 spec.md §3.4).
    expectFieldStructure(passwordField, {
      errorId: "new-password-error",
      hintId: "new-password-hint",
    });
    expect(screen.queryByText(passwordResetTexts.apiErrorTitle)).toBeNull();
    expect(
      screen.queryByText(
        `${passwordResetTexts.newPasswordLabel}: ${fieldErrorTexts.password_rejected}`,
      ),
    ).not.toBeNull();
    expect(signOutMock).not.toHaveBeenCalled();
  });

  it("test_new_password_form_asks_for_a_new_link_on_recent_login_required", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildPasswordChangeError(403, "recent_login_required"),
    );
    const onNewLinkNeeded = renderNewPasswordForm();

    // Act
    submitPasswords();

    // Assert
    await waitFor(() => expect(onNewLinkNeeded).toHaveBeenCalledTimes(1));
    expect(onNewLinkNeeded).toHaveBeenCalledWith("link_too_old");
    expect(signOutMock).not.toHaveBeenCalled();
  });

  it("test_new_password_form_shows_the_api_error_text_for_other_errors", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildPasswordChangeError(503, "service_unavailable"),
    );
    const onNewLinkNeeded = renderNewPasswordForm();

    // Act
    submitPasswords();

    // Assert
    await waitForText(errorTexts.service_unavailable);
    expect(screen.queryByText(passwordResetTexts.apiErrorTitle)).not.toBeNull();
    expect(onNewLinkNeeded).not.toHaveBeenCalled();
    expect(signOutMock).not.toHaveBeenCalled();
  });

  it("test_new_password_form_treats_a_missing_session_as_an_invalid_link", async () => {
    // Arrange
    getAccessTokenMock.mockRejectedValue(
      buildPasswordChangeError(401, "authentication_required"),
    );
    const onNewLinkNeeded = renderNewPasswordForm();

    // Act
    submitPasswords();

    // Assert
    await waitFor(() => expect(onNewLinkNeeded).toHaveBeenCalledTimes(1));
    expect(onNewLinkNeeded).toHaveBeenCalledWith("invalid_link");
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_new_password_form_keeps_the_link_after_a_cut_off_refresh", async () => {
    // Arrange
    getAccessTokenMock.mockRejectedValue(new SessionUnavailableError());
    const onNewLinkNeeded = renderNewPasswordForm();

    // Act
    submitPasswords();

    // Assert
    await waitForText(errorTexts.network_error);
    expect(onNewLinkNeeded).not.toHaveBeenCalled();
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_new_password_form_clears_the_mark_when_the_logout_throws", async () => {
    // Arrange: the browser storage fails during the logout.
    signOutMock.mockRejectedValue(new Error("Storage failed"));
    renderNewPasswordForm();

    // Act
    submitPasswords();

    // Assert: the general text shows, and the mark does not stay.
    await waitForText(errorTexts.fallback);
    expect(takePasswordChangedLogout()).toBe(false);
  });

  it("test_new_password_toggles_control_inputs_without_pressed", () => {
    // Act
    renderNewPasswordForm();

    // Assert: each button names its input; its label says the action, so
    // there is no aria-pressed (MEMORY D-312 P3).
    const showPasswordButton = getButton(passwordResetTexts.showNewPassword);
    const showRepeatButton = getButton(passwordResetTexts.showRepeatedPassword);
    expect([
      showPasswordButton.getAttribute("aria-controls"),
      showRepeatButton.getAttribute("aria-controls"),
    ]).toEqual([
      getField(passwordResetTexts.newPasswordLabel).id,
      getField(passwordResetTexts.passwordRepeatLabel).id,
    ]);
    expect([
      showPasswordButton.hasAttribute("aria-pressed"),
      showRepeatButton.hasAttribute("aria-pressed"),
    ]).toEqual([false, false]);
  });

  it("test_new_password_toggles_are_32px_and_44px_on_touch", () => {
    // Act
    renderNewPasswordForm();

    // Assert: 32px, 44px on touch screens (S-06 v1.1 spec.md §2).
    for (const buttonName of [
      passwordResetTexts.showNewPassword,
      passwordResetTexts.showRepeatedPassword,
    ]) {
      expect(Array.from(getButton(buttonName).classList)).toEqual(
        expect.arrayContaining(["size-8", "pointer-coarse:size-11"]),
      );
    }
  });

  it("test_new_password_submit_has_sweep_and_arrow", () => {
    // Act
    renderNewPasswordForm();

    // Assert: the sweep and the arrow after the text (design.html
    // `btn-sweep`, lucide `arrow-right`).
    const submitButton = getButton(passwordResetTexts.newPasswordSubmit);
    expect(Array.from(submitButton.classList)).toContain("btn-sweep");
    const lastButtonElement = submitButton.lastElementChild;
    expect(lastButtonElement?.getAttribute("data-icon")).toBe("inline-end");
    expect(lastButtonElement?.getAttribute("aria-hidden")).toBe("true");
  });
});
