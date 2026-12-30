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
import type { SupportedLocale } from "@/i18n/locale-settings";
import { ApiError } from "@/lib/api/client";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

// The mocks are created before vi.mock runs, so the factories can use them.
const {
  fakeApiClient,
  fakeBrowserNavigation,
  fakeMfa,
  signOutMock,
  verifyOtpMock,
} = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  fakeBrowserNavigation: { replaceLocation: vi.fn() },
  fakeMfa: { listFactors: vi.fn(), challenge: vi.fn(), verify: vi.fn() },
  signOutMock: vi.fn(),
  verifyOtpMock: vi.fn(),
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({
    // A session that needs no refresh before the code check.
    getSession: async () => ({
      data: { session: { access_token: "invented-aal1-access-token" } },
      error: null,
    }),
    mfa: fakeMfa,
    signOut: signOutMock,
    verifyOtp: verifyOtpMock,
  }),
}));

// jsdom cannot load a new page, so the full page load is a fake.
vi.mock("@/lib/browser-navigation", () => ({
  replaceLocation: fakeBrowserNavigation.replaceLocation,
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
const testFactorId = "invented-factor-id";
const testCode = "123456";

// The texts of the code step; it is the one of the login (SCREENS S-03).
const loginTexts = englishMessages.login;

/**
 * Build an invented access token. Only its `aal` claim matters.
 *
 * @param assuranceLevel - The `aal` claim.
 * @returns The token.
 */
function buildAccessToken(assuranceLevel: "aal1" | "aal2"): string {
  return `invented.${btoa(JSON.stringify({ aal: assuranceLevel }))}.invented`;
}

/**
 * Let the fake Supabase accept the link with a session.
 *
 * @param assuranceLevel - The `aal` claim of the session.
 * @param factorStatuses - The status of each factor of the user.
 */
function acceptLink(
  assuranceLevel: "aal1" | "aal2",
  factorStatuses: ("verified" | "unverified")[],
) {
  const user = {
    id: "user-id",
    factors: factorStatuses.map((status) => ({ status })),
  };
  verifyOtpMock.mockResolvedValue({
    data: {
      user,
      session: { access_token: buildAccessToken(assuranceLevel), user },
    },
    error: null,
  });
}

/** Type a code in the code step and press Verify. */
function sendCode() {
  fireEvent.change(screen.getByLabelText(loginTexts.secondFactorCodeLabel), {
    target: { value: testCode },
  });
  fireEvent.click(
    screen.getByRole("button", { name: loginTexts.secondFactorSubmit }),
  );
}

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
 * @param locale - The UI language; English by default.
 * @returns The element to render.
 */
function buildFlowElement(locale: SupportedLocale = "en") {
  return (
    <NextIntlClientProvider
      locale={locale}
      messages={locale === "bn" ? bengaliMessages : englishMessages}
    >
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

/**
 * Wait until the page title has the given name; it fails on its own
 * assert. The accent `<em>` splits the title text, so a text match on the
 * whole title finds nothing.
 *
 * @param titleText - The whole title.
 */
async function waitForTitle(titleText: string): Promise<void> {
  await waitFor(() =>
    expect(
      screen.queryByRole("heading", { level: 1, name: titleText }),
    ).not.toBeNull(),
  );
}

/**
 * Assert that the title is one text with its last word in the accent
 * `<em>` (DESIGN_HANDOFF §5 "Rules to come"; S-06 v1.1 spec.md §2).
 *
 * @param titleText - The whole title.
 * @param accentWord - The last word of the title.
 */
function expectAccentTitle(titleText: string, accentWord: string) {
  const heading = screen.getByRole("heading", { level: 1 });
  expect(heading.textContent).toBe(titleText);
  const accentElements = heading.querySelectorAll("em");
  expect(accentElements).toHaveLength(1);
  expect(accentElements[0].textContent).toBe(accentWord);
  expect(Array.from(accentElements[0].classList)).toContain("accent-word");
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
  acceptLink("aal1", []);
  fakeBrowserNavigation.replaceLocation.mockReset();
  fakeMfa.listFactors.mockReset();
  fakeMfa.listFactors.mockResolvedValue({
    data: { totp: [{ id: testFactorId }] },
    error: null,
  });
  fakeMfa.challenge.mockReset();
  fakeMfa.challenge.mockResolvedValue({
    data: { id: "invented-challenge-id" },
    error: null,
  });
  fakeMfa.verify.mockReset();
  fakeMfa.verify.mockResolvedValue({
    data: { access_token: buildAccessToken("aal2") },
    error: null,
  });
  window.history.replaceState(null, "", recoveryLinkPath);
});

describe("PasswordResetFlow: second factor", () => {
  it("test_reset_flow_asks_for_the_code_when_the_user_has_2fa", async () => {
    // Arrange
    acceptLink("aal1", ["verified"]);

    // Act
    render(buildFlowElement());

    // Assert: the code step, and no new-password form yet.
    await waitForTitle(loginTexts.secondFactorTitle);
    expect(document.activeElement).toBe(
      screen.getByLabelText(loginTexts.secondFactorCodeLabel),
    );
    expect(
      screen.queryByLabelText(passwordResetTexts.newPasswordLabel),
    ).toBeNull();
  });

  it("test_reset_flow_shows_the_password_form_after_a_right_code", async () => {
    // Arrange
    acceptLink("aal1", ["verified"]);
    render(buildFlowElement());
    await waitForTitle(loginTexts.secondFactorTitle);

    // Act
    sendCode();

    // Assert: the focus moves on, because the code field is gone. The page
    // needs no account, so no `GET /me` is sent.
    await waitForTitle(passwordResetTexts.newPasswordTitle);
    expect(fakeMfa.verify).toHaveBeenCalledWith({
      factorId: testFactorId,
      challengeId: "invented-challenge-id",
      code: testCode,
    });
    expect(document.activeElement).toBe(
      screen.getByLabelText(passwordResetTexts.newPasswordLabel),
    );
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_reset_flow_keeps_the_code_step_after_a_wrong_code", async () => {
    // Arrange
    acceptLink("aal1", ["verified"]);
    fakeMfa.verify.mockResolvedValue({ data: null, error: { status: 422 } });
    render(buildFlowElement());
    await waitForTitle(loginTexts.secondFactorTitle);

    // Act
    sendCode();

    // Assert
    await waitFor(() =>
      expect(
        screen
          .getByLabelText(loginTexts.secondFactorCodeLabel)
          .getAttribute("aria-invalid"),
      ).toBe("true"),
    );
    expect(
      screen.queryByLabelText(passwordResetTexts.newPasswordLabel),
    ).toBeNull();
    expect(signOutMock).not.toHaveBeenCalled();
  });

  it("test_reset_flow_cancel_ends_the_session_and_opens_the_login", async () => {
    // Arrange
    acceptLink("aal1", ["verified"]);
    render(buildFlowElement());
    await waitForTitle(loginTexts.secondFactorTitle);

    // Act
    fireEvent.click(
      screen.getByRole("button", { name: loginTexts.secondFactorCancel }),
    );

    // Assert: only this browser logs out, and no other form flashes up.
    await waitFor(() =>
      expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledTimes(1),
    );
    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledWith("/login");
    expect(signOutMock).toHaveBeenCalledWith({ scope: "local" });
    expect(
      screen.queryByLabelText(passwordResetTexts.newPasswordLabel),
    ).toBeNull();
  });

  it("test_reset_flow_skips_the_code_for_an_unfinished_2fa_setup", async () => {
    // Arrange
    acceptLink("aal1", ["unverified"]);

    // Act
    render(buildFlowElement());

    // Assert: the form as before, and the focus stays where it was.
    await waitForTitle(passwordResetTexts.newPasswordTitle);
    expect(document.activeElement).toBe(document.body);
  });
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
    await waitForTitle(passwordResetTexts.newPasswordTitle);
    expect(verifyOtpMock).toHaveBeenCalledTimes(1);
  });

  it("test_reset_flow_shows_the_new_password_form_after_a_valid_link", async () => {
    // Act
    render(buildFlowElement());

    // Assert
    await waitForTitle(passwordResetTexts.newPasswordTitle);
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
    await waitForTitle(passwordResetTexts.newPasswordTitle);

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

    // Assert: the start state is the title with its accent word.
    expect(serverMarkup).toContain(
      'Reset <em class="accent-word">password</em></h1>',
    );
    expect(serverMarkup).not.toContain(passwordResetTexts.checkingLinkText);
    expect(serverMarkup).not.toContain(passwordResetTexts.emailLabel);
    expect(verifyOtpMock).not.toHaveBeenCalled();
  });

  it("test_reset_flow_wraps_last_title_word_in_em", () => {
    // Arrange
    window.history.replaceState(null, "", "/reset-password");

    // Act
    render(buildFlowElement());

    // Assert: "password" is the accent word (S-06 v1.1 spec.md §2).
    expectAccentTitle(passwordResetTexts.title, "password");
  });

  it("test_reset_flow_in_bengali_puts_last_word_in_em", () => {
    // Arrange
    window.history.replaceState(null, "", "/reset-password");

    // Act
    render(buildFlowElement("bn"));

    // Assert: the last word after the last space.
    expectAccentTitle(bengaliMessages.passwordReset.title, "করুন");
  });

  it("test_reset_flow_new_password_title_wraps_last_word_in_em", async () => {
    // Act
    render(buildFlowElement());

    // Assert: the new password step has its own title with the same rule.
    await waitForTitle(passwordResetTexts.newPasswordTitle);
    expectAccentTitle(passwordResetTexts.newPasswordTitle, "password");
  });

  it("test_reset_flow_shows_link_alert_above_the_request_text", async () => {
    // Arrange
    refuseLink(403);

    // Act
    render(buildFlowElement());

    // Assert: title, then the alert, then the request text (spec.md §2).
    await waitForText(passwordResetTexts.invalidLinkTitle);
    const linkAlert = screen.getByRole("alert");
    const requestText = screen.getByText(passwordResetTexts.requestText);
    expect(
      linkAlert.compareDocumentPosition(requestText) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(
      screen
        .getByRole("heading", { level: 1 })
        .compareDocumentPosition(linkAlert) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });
});
