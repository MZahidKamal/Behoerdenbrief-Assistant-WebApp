/**
 * Component tests for the password reset page content (SCREENS S-06;
 * MEMORY D-145, D-236): the request form without a link, the link check
 * with Supabase Auth, and the new-password form. The Supabase auth client,
 * the API client and the session hook are fakes, so no network call is
 * made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { StrictMode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PasswordResetFlow } from "@/features/users/components/PasswordResetFlow";
import { ApiError } from "@/lib/api/client";
import englishMessages from "@/messages/en.json";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, signOutMock, verifyOtpMock } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  signOutMock: vi.fn(),
  verifyOtpMock: vi.fn(),
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({
    signOut: signOutMock,
    verifyOtp: verifyOtpMock,
  }),
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: null,
    getAccessToken: async () => "invented-access-token",
  }),
}));

// Short names for the English texts the tests look for.
const passwordResetTexts = englishMessages.passwordReset;
const errorTexts = englishMessages.errors;

// Invented values.
const testTokenHash = "invented-token-hash";
const recoveryLinkPath = `/reset-password?token_hash=${testTokenHash}&type=recovery`;
const testPassword = "a-long-passphrase-2026";

/**
 * Let the fake Supabase refuse the link.
 *
 * @param status - The HTTP status of the Supabase answer.
 */
function refuseLink(status: number) {
  verifyOtpMock.mockResolvedValue({
    data: { user: null, session: null },
    error: { status, code: "otp_expired", message: "Supabase message" },
  });
}

/**
 * Build the page content inside the providers.
 *
 * @returns The element to render.
 */
function buildFlowElement() {
  return (
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={new QueryClient()}>
        <PasswordResetFlow />
      </QueryClientProvider>
    </NextIntlClientProvider>
  );
}

/**
 * Wait until a text shows; it fails on its own assert.
 *
 * @param text - The visible text.
 */
async function waitForText(text: string): Promise<void> {
  await waitFor(() => expect(screen.queryByText(text)).not.toBeNull());
}

/** Assert that the request form with its email field is shown. */
function expectRequestForm() {
  expect(screen.queryByLabelText(passwordResetTexts.emailLabel)).not.toBeNull();
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  signOutMock.mockReset();
  verifyOtpMock.mockReset();
  signOutMock.mockResolvedValue({ error: null });
  verifyOtpMock.mockResolvedValue({
    data: { user: { id: "user-id" }, session: { access_token: "token" } },
    error: null,
  });
  window.history.replaceState(null, "", recoveryLinkPath);
});

describe("PasswordResetFlow", () => {
  it("test_reset_flow_shows_the_request_form_without_a_recovery_link", () => {
    // Arrange
    window.history.replaceState(null, "", "/reset-password");

    // Act
    render(buildFlowElement());

    // Assert
    expect(
      screen.queryByRole("heading", { name: passwordResetTexts.title }),
    ).not.toBeNull();
    expectRequestForm();
    expect(verifyOtpMock).not.toHaveBeenCalled();
  });

  it("test_reset_flow_removes_the_token_from_the_url_before_the_check", async () => {
    // Arrange: note the URL at the moment of the check.
    const locationsAtCheck: string[] = [];
    verifyOtpMock.mockImplementation(async () => {
      locationsAtCheck.push(
        `${window.location.pathname}${window.location.search}`,
      );
      return { data: { user: null, session: null }, error: { status: 403 } };
    });

    // Act
    render(buildFlowElement());

    // Assert
    await waitFor(() => expect(verifyOtpMock).toHaveBeenCalledTimes(1));
    expect(locationsAtCheck).toEqual(["/reset-password"]);
  });

  it("test_reset_flow_checks_the_link_with_verify_otp_and_type_recovery", async () => {
    // Act
    render(buildFlowElement());

    // Assert: the status text shows while the link is checked.
    expect(screen.queryByText(passwordResetTexts.checkingLinkText)).not.toBeNull();
    await waitFor(() => expect(verifyOtpMock).toHaveBeenCalledTimes(1));
    expect(verifyOtpMock).toHaveBeenCalledWith({
      token_hash: testTokenHash,
      type: "recovery",
    });
  });

  it("test_reset_flow_checks_the_link_only_once_in_strict_mode", async () => {
    // Act: Strict Mode runs the effects twice.
    render(<StrictMode>{buildFlowElement()}</StrictMode>);

    // Assert
    await waitForText(passwordResetTexts.newPasswordTitle);
    expect(verifyOtpMock).toHaveBeenCalledTimes(1);
  });

  it("test_reset_flow_shows_the_new_password_form_after_a_valid_link", async () => {
    // Act
    render(buildFlowElement());

    // Assert
    await waitForText(passwordResetTexts.newPasswordTitle);
    expect(
      screen.queryByLabelText(passwordResetTexts.newPasswordLabel),
    ).not.toBeNull();
    expect(screen.queryByLabelText(passwordResetTexts.emailLabel)).toBeNull();
  });

  it("test_reset_flow_shows_the_invalid_link_alert_and_request_form_on_403", async () => {
    // Arrange
    refuseLink(403);

    // Act
    render(buildFlowElement());

    // Assert
    await waitForText(passwordResetTexts.invalidLinkTitle);
    expect(screen.queryByText(passwordResetTexts.invalidLinkText)).not.toBeNull();
    expectRequestForm();
  });

  it("test_reset_flow_shows_the_rate_limit_text_when_the_check_gets_429", async () => {
    // Arrange
    refuseLink(429);

    // Act
    render(buildFlowElement());

    // Assert
    await waitForText(errorTexts.rate_limited);
    expect(screen.queryByText(passwordResetTexts.invalidLinkTitle)).toBeNull();
    expectRequestForm();
  });

  it("test_reset_flow_goes_back_to_the_request_form_after_recent_login", async () => {
    // Arrange: the link works, but the password is sent too late.
    fakeApiClient.requestApi.mockRejectedValue(
      new ApiError({
        status: 403,
        code: "recent_login_required",
        title: "Request failed",
        detail: null,
        instance: "/api/v1/me/password",
        fieldErrors: [],
      }),
    );
    render(buildFlowElement());
    await waitForText(passwordResetTexts.newPasswordTitle);

    // Act
    fireEvent.change(
      screen.getByLabelText(passwordResetTexts.newPasswordLabel),
      { target: { value: testPassword } },
    );
    fireEvent.change(
      screen.getByLabelText(passwordResetTexts.passwordRepeatLabel),
      { target: { value: testPassword } },
    );
    fireEvent.click(
      screen.getByRole("button", { name: passwordResetTexts.newPasswordSubmit }),
    );

    // Assert
    await waitForText(passwordResetTexts.linkTooOldTitle);
    expect(screen.queryByText(passwordResetTexts.linkTooOldText)).not.toBeNull();
    expectRequestForm();
  });

  it("test_reset_flow_shows_the_service_text_when_the_link_check_throws", async () => {
    // Arrange: the check throws, for example when the storage fails.
    verifyOtpMock.mockRejectedValue(new Error("Storage failed"));

    // Act
    render(buildFlowElement());

    // Assert
    await waitForText(errorTexts.service_unavailable);
    expectRequestForm();
  });

  it("test_reset_flow_server_render_shows_only_the_title", () => {
    // Act: the server cannot read the URL, even when it has a link.
    const serverMarkup = renderToStaticMarkup(buildFlowElement());

    // Assert
    expect(serverMarkup).toContain(passwordResetTexts.title);
    expect(serverMarkup).not.toContain(passwordResetTexts.checkingLinkText);
    expect(serverMarkup).not.toContain(passwordResetTexts.emailLabel);
    expect(verifyOtpMock).not.toHaveBeenCalled();
  });
});
