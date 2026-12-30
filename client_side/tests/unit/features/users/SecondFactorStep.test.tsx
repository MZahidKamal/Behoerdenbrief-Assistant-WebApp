/**
 * Component tests for the 2FA code step of the login (SCREENS S-03;
 * SECURITY §4.1; MEMORY D-292). The step reads its texts with next-intl
 * and checks the code with TanStack Query, so each test renders it inside
 * both providers with the real English messages. The Supabase auth client
 * and the API client are fakes, so no network call is made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SecondFactorStep } from "@/features/users/components/SecondFactorStep";
import { ApiError } from "@/lib/api/client";
import englishMessages from "@/messages/en.json";
import { expectFieldStructure } from "@/tests/support/field-structure";
import { buildOwnAccount } from "@/tests/support/own-account";
import {
  buildFactorList,
  buildTotpFactor,
  testChallengeId,
  testTotpFactorId,
} from "@/tests/support/second-factor";
import { submitInBrowserOrder } from "@/tests/support/submit-in-browser-order";

// The mocks are created before vi.mock runs, so the factories can use them.
const fakes = vi.hoisted(() => ({
  requestApi: vi.fn(),
  signOut: vi.fn(),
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
    // A session that needs no refresh before the code check.
    getSession: async () => ({
      data: { session: { access_token: "invented-aal1-access-token" } },
      error: null,
    }),
    signOut: fakes.signOut,
    mfa: {
      listFactors: fakes.listFactors,
      challenge: fakes.challenge,
      verify: fakes.verify,
    },
  }),
}));

// Short names for the English texts the tests look for.
const loginTexts = englishMessages.login;
const fieldErrorTexts = englishMessages.fieldErrors;
const errorTexts = englishMessages.errors;

// The token of the session after a good code.
const secondFactorAccessToken = "invented-aal2-access-token";

// The ids of the code field and its error text.
const codeFieldId = "login-second-factor-code";
const codeErrorId = "login-second-factor-code-error";

/**
 * Render the step with fake callbacks.
 *
 * @returns The two callbacks.
 */
function renderSecondFactorStep() {
  const onLoggedIn = vi.fn();
  const onCancelled = vi.fn();
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={new QueryClient()}>
        <SecondFactorStep onLoggedIn={onLoggedIn} onCancelled={onCancelled} />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return { onLoggedIn, onCancelled };
}

/**
 * Give the button with the given name; a missing button fails the assert.
 *
 * @param buttonName - The accessible name of the button.
 * @returns The button.
 */
function getButton(buttonName: string): HTMLButtonElement {
  return screen.getByRole<HTMLButtonElement>("button", { name: buttonName });
}

/**
 * Type a code into the code field.
 *
 * @param code - The typed code.
 */
function typeCode(code: string) {
  fireEvent.change(screen.getByLabelText(loginTexts.secondFactorCodeLabel), {
    target: { value: code },
  });
}

/**
 * Build a Supabase error answer.
 *
 * @param status - The HTTP status.
 * @returns The answer without data.
 */
function buildAuthErrorAnswer(status: number) {
  return {
    data: null,
    error: { status, code: "invented_code", message: "Supabase message" },
  };
}

beforeEach(() => {
  fakes.requestApi.mockReset();
  fakes.requestApi.mockResolvedValue(buildOwnAccount());
  fakes.signOut.mockReset();
  fakes.signOut.mockResolvedValue({ error: null });
  fakes.listFactors.mockReset();
  fakes.listFactors.mockResolvedValue(
    buildFactorList([buildTotpFactor(testTotpFactorId, "verified")]),
  );
  fakes.challenge.mockReset();
  fakes.challenge.mockResolvedValue({
    data: { id: testChallengeId, type: "totp", expires_at: 0 },
    error: null,
  });
  fakes.verify.mockReset();
  fakes.verify.mockResolvedValue({
    data: { access_token: secondFactorAccessToken },
    error: null,
  });
});

describe("SecondFactorStep", () => {
  it("test_render_second_factor_step_uses_44px_lg_submit_button", () => {
    // Act
    renderSecondFactorStep();

    // Assert: the full-width main button of an auth page is size lg
    // (Design System v2.1 spec.md §3.5).
    const submitButton = document.querySelector("button[type='submit']");
    expect(Array.from(submitButton?.classList ?? [])).toContain("min-h-11");
  });

  it("test_second_factor_step_focuses_code_field_when_it_opens", () => {
    // Act
    renderSecondFactorStep();

    // Assert
    expect(document.activeElement?.id).toBe(codeFieldId);
  });

  it("test_second_factor_step_good_code_reads_account_with_aal2_token", async () => {
    // Arrange
    const ownAccount = buildOwnAccount();
    fakes.requestApi.mockResolvedValue(ownAccount);
    const { onLoggedIn } = renderSecondFactorStep();
    typeCode(" 123456 ");

    // Act
    fireEvent.click(getButton(loginTexts.secondFactorSubmit));

    // Assert
    await waitFor(() => {
      expect(onLoggedIn).toHaveBeenCalledExactlyOnceWith(ownAccount);
    });
    expect(fakes.challenge).toHaveBeenCalledExactlyOnceWith({
      factorId: testTotpFactorId,
    });
    expect(fakes.verify).toHaveBeenCalledExactlyOnceWith({
      factorId: testTotpFactorId,
      challengeId: testChallengeId,
      code: "123456",
    });
    expect(fakes.requestApi).toHaveBeenCalledExactlyOnceWith("/api/v1/me", {
      method: "GET",
      accessToken: secondFactorAccessToken,
    });
    expect(fakes.signOut).not.toHaveBeenCalled();
  });

  it("test_second_factor_step_wrong_code_shows_field_error_and_summary", async () => {
    // Arrange: Supabase refuses the code.
    fakes.verify.mockResolvedValue(buildAuthErrorAnswer(422));
    const { onLoggedIn } = renderSecondFactorStep();
    typeCode("654321");

    // Act
    fireEvent.click(getButton(loginTexts.secondFactorSubmit));

    // Assert
    await waitFor(() => {
      expect(document.getElementById(codeErrorId)?.textContent).toBe(
        fieldErrorTexts.second_factor_code_wrong,
      );
      expect(document.activeElement?.textContent).toContain(
        loginTexts.errorSummaryTitle,
      );
    });
    expect(screen.queryByText(loginTexts.apiErrorTitle)).toBeNull();
    expect(onLoggedIn).not.toHaveBeenCalled();
  });

  it("test_second_factor_step_empty_code_focuses_error_summary", async () => {
    // Arrange
    renderSecondFactorStep();

    // Act
    await submitInBrowserOrder(getButton(loginTexts.secondFactorSubmit));

    // Assert
    expect(document.getElementById(codeErrorId)?.textContent).toBe(
      fieldErrorTexts.six_digits_required,
    );
    expect(document.activeElement?.textContent).toContain(
      loginTexts.errorSummaryTitle,
    );
    expect(fakes.verify).not.toHaveBeenCalled();
  });

  it("test_second_factor_code_shows_error_then_hint_under_the_input", async () => {
    // Arrange
    renderSecondFactorStep();

    // Act
    await submitInBrowserOrder(getButton(loginTexts.secondFactorSubmit));

    // Assert: input, then the error and the hint (Design System v2.1
    // spec.md §3.4 "Field structure").
    expectFieldStructure(
      screen.getByLabelText(loginTexts.secondFactorCodeLabel),
      { errorId: codeErrorId, hintId: "login-second-factor-code-hint" },
    );
  });

  it("test_second_factor_step_cancel_ends_login_in_this_browser_only", async () => {
    // Arrange
    const { onCancelled } = renderSecondFactorStep();

    // Act
    fireEvent.click(getButton(loginTexts.secondFactorCancel));

    // Assert
    await waitFor(() => {
      expect(onCancelled).toHaveBeenCalledTimes(1);
    });
    expect(fakes.signOut).toHaveBeenCalledExactlyOnceWith({ scope: "local" });
  });

  it("test_second_factor_step_cancel_works_again_after_an_error", async () => {
    // Arrange: the browser storage refuses to remove the session.
    const logoutErrorText = englishMessages.logout.errorText;
    fakes.signOut.mockRejectedValueOnce(new Error("Storage failed"));
    const { onCancelled } = renderSecondFactorStep();
    const cancelButton = getButton(loginTexts.secondFactorCancel);

    // Act
    fireEvent.click(cancelButton);

    // Assert: while it runs, no code can be sent beside it.
    expect(getButton(loginTexts.secondFactorSubmit).disabled).toBe(true);
    await waitFor(() => {
      expect(screen.queryByText(logoutErrorText)).not.toBeNull();
    });
    expect(cancelButton.getAttribute("aria-busy")).not.toBe("true");
    expect(getButton(loginTexts.secondFactorSubmit).disabled).toBe(false);
    expect(onCancelled).not.toHaveBeenCalled();

    // A second click works, and the old error is gone.
    fireEvent.click(cancelButton);
    expect(screen.queryByText(logoutErrorText)).toBeNull();
    await waitFor(() => {
      expect(onCancelled).toHaveBeenCalledTimes(1);
    });
  });

  it.each(["listFactors", "challenge", "verify"] as const)(
    "test_second_factor_step_auth_error_shows_service_text %s",
    async (failingStep) => {
      // Arrange: one step of the check fails on the server side.
      fakes[failingStep].mockResolvedValue(buildAuthErrorAnswer(500));
      const { onLoggedIn } = renderSecondFactorStep();
      typeCode("123456");

      // Act
      fireEvent.click(getButton(loginTexts.secondFactorSubmit));

      // Assert
      expect(await screen.findByText(errorTexts.service_unavailable)).not.toBeNull();
      expect(document.getElementById(codeErrorId)).toBeNull();
      expect(onLoggedIn).not.toHaveBeenCalled();
    },
  );

  it("test_second_factor_step_without_verified_factor_shows_service_text", async () => {
    // Arrange: the factor was removed in another tab.
    fakes.listFactors.mockResolvedValue(buildFactorList([]));
    renderSecondFactorStep();
    typeCode("123456");

    // Act
    fireEvent.click(getButton(loginTexts.secondFactorSubmit));

    // Assert
    expect(await screen.findByText(errorTexts.service_unavailable)).not.toBeNull();
    expect(fakes.challenge).not.toHaveBeenCalled();
  });

  it("test_second_factor_step_own_account_error_signs_out_locally", async () => {
    // Arrange: the API refuses `GET /api/v1/me` after a good code.
    fakes.requestApi.mockRejectedValue(
      new ApiError({
        status: 500,
        code: "internal_error",
        title: "Request failed",
        detail: null,
        instance: "/api/v1/me",
        fieldErrors: [],
      }),
    );
    const { onLoggedIn } = renderSecondFactorStep();
    typeCode("123456");

    // Act
    fireEvent.click(getButton(loginTexts.secondFactorSubmit));

    // Assert
    expect(await screen.findByText(loginTexts.apiErrorTitle)).not.toBeNull();
    expect(fakes.signOut).toHaveBeenCalledExactlyOnceWith({ scope: "local" });
    expect(onLoggedIn).not.toHaveBeenCalled();
  });

  it.each(["cancel", "failed_login"] as const)(
    "test_%s_goes_on_after_three_seconds_without_a_network",
    async (way) => {
      // Arrange: the logout request never gets an answer.
      vi.useFakeTimers();
      const logoutRequest = Promise.withResolvers<{ error: null }>();
      fakes.signOut.mockReturnValue(logoutRequest.promise);
      fakes.requestApi.mockRejectedValue(new Error("Failed to fetch"));
      const { onCancelled } = renderSecondFactorStep();
      const hasGoneOn = () =>
        way === "cancel"
          ? onCancelled.mock.calls.length === 1
          : screen.queryByText(loginTexts.apiErrorTitle) !== null;
      try {
        // Act
        typeCode("123456");
        fireEvent.click(
          getButton(
            way === "cancel"
              ? loginTexts.secondFactorCancel
              : loginTexts.secondFactorSubmit,
          ),
        );
        await act(() => vi.advanceTimersByTimeAsync(2900));
        expect(fakes.signOut).toHaveBeenCalledTimes(1);
        expect(hasGoneOn()).toBe(false);
        await act(() => vi.advanceTimersByTimeAsync(200));

        // Assert
        expect(hasGoneOn()).toBe(true);
      } finally {
        // The next test starts without a running logout.
        logoutRequest.resolve({ error: null });
        await vi.advanceTimersByTimeAsync(0);
        vi.useRealTimers();
      }
    },
  );
});
