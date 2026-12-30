/**
 * Component tests for the 2FA settings of the security card (SCREENS
 * S-13; SECURITY §4.1; MEMORY D-292): the state, the setup with the QR
 * code, the code checks and turning 2FA off. The Supabase auth client is
 * a fake, so no network call is made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { Activity } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  TwoFactorSettings,
  type TwoFactorSettingsProps,
} from "@/features/profile/components/TwoFactorSettings";
import englishMessages from "@/messages/en.json";
import { expectFieldStructure } from "@/tests/support/field-structure";
import {
  buildFactorList,
  buildTotpFactor,
  testChallengeId,
  testTotpFactorId,
} from "@/tests/support/second-factor";

// The mocks are created before vi.mock runs, so the factory can use them.
const fakes = vi.hoisted(() => ({
  listFactors: vi.fn(),
  enroll: vi.fn(),
  unenroll: vi.fn(),
  challenge: vi.fn(),
  verify: vi.fn(),
  getSession: vi.fn(),
  refreshSession: vi.fn(),
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({
    mfa: fakes,
    getSession: fakes.getSession,
    refreshSession: fakes.refreshSession,
  }),
}));

// Short names for the English texts the tests look for.
const profileTexts = englishMessages.profile;
const fieldErrorTexts = englishMessages.fieldErrors;
const errorTexts = englishMessages.errors;

// The new factor of a setup, and an old setup that was left half-way.
const newFactorId = "invented-new-factor-id";
const oldSetupFactorId = "invented-old-setup-factor-id";

// An invented QR code with characters that a URL must encode.
const inventedQrCode = '<svg xmlns="http://www.w3.org/2000/svg"><g id="a#b%c"/></svg>';
const inventedSecret = "INVENTEDSECRETKEY";

// The prefix of an image `data:` URL of an SVG.
const qrCodeDataUrlPrefix = "data:image/svg+xml;utf-8,";

/**
 * Render the 2FA settings inside the providers, on a page that can be left:
 * Next.js keeps a left page hidden in the document with React Activity.
 *
 * @param twoFactorSettingsProps - The props; none if not given.
 * @returns A function that shows or hides the page.
 */
function renderTwoFactorSettings(
  twoFactorSettingsProps: TwoFactorSettingsProps = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const buildPage = (mode: "visible" | "hidden") => (
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <Activity mode={mode}>
          <TwoFactorSettings {...twoFactorSettingsProps} />
        </Activity>
      </QueryClientProvider>
    </NextIntlClientProvider>
  );
  const { rerender } = render(buildPage("visible"));
  return (mode: "visible" | "hidden") => rerender(buildPage(mode));
}

/**
 * Give the button with the given name once it is on the page.
 *
 * @param buttonName - The accessible name of the button.
 * @returns The button.
 */
async function findButton(buttonName: string): Promise<HTMLButtonElement> {
  return screen.findByRole<HTMLButtonElement>("button", { name: buttonName });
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
 * Type a code into the code field and click the given button.
 *
 * @param code - The typed code.
 * @param submitText - The text of the submit button.
 */
function submitCode(code: string, submitText: string) {
  fireEvent.change(screen.getByLabelText(profileTexts.twoFactorCodeLabel), {
    target: { value: code },
  });
  fireEvent.click(getButton(submitText));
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

/** Let the user have a verified factor. */
function giveVerifiedFactor() {
  fakes.listFactors.mockResolvedValue(
    buildFactorList([buildTotpFactor(testTotpFactorId, "verified")]),
  );
}

/** Open the setup from the off state. */
async function openSetup() {
  fireEvent.click(await findButton(profileTexts.turnOnTwoFactorButton));
  await screen.findByAltText(profileTexts.twoFactorQrCodeAlt);
}

beforeEach(() => {
  fakes.getSession.mockReset();
  fakes.getSession.mockResolvedValue({
    data: { session: { access_token: "invented-access-token" } },
    error: null,
  });
  fakes.refreshSession.mockReset();
  fakes.refreshSession.mockResolvedValue({ data: {}, error: null });
  fakes.listFactors.mockReset();
  fakes.listFactors.mockResolvedValue(buildFactorList([]));
  fakes.enroll.mockReset();
  fakes.enroll.mockResolvedValue({
    data: {
      id: newFactorId,
      type: "totp",
      // Like auth-js: the SVG text with the `data:` prefix, not encoded.
      totp: {
        qr_code: `${qrCodeDataUrlPrefix}${inventedQrCode}`,
        secret: inventedSecret,
        uri: "otpauth://x",
      },
    },
    error: null,
  });
  fakes.unenroll.mockReset();
  fakes.unenroll.mockResolvedValue({ data: { id: "removed" }, error: null });
  fakes.challenge.mockReset();
  fakes.challenge.mockResolvedValue({
    data: { id: testChallengeId, type: "totp", expires_at: 0 },
    error: null,
  });
  fakes.verify.mockReset();
  fakes.verify.mockResolvedValue({
    data: { access_token: "invented-aal2-access-token" },
    error: null,
  });
});

describe("TwoFactorSettings", () => {
  it("test_two_factor_settings_shows_off_text_and_turn_on_button", async () => {
    // Act
    renderTwoFactorSettings();

    // Assert
    expect(await screen.findByText(profileTexts.twoFactorOffText)).not.toBeNull();
    expect(getButton(profileTexts.turnOnTwoFactorButton)).not.toBeNull();
  });

  it("test_two_factor_settings_shows_on_text_and_turn_off_button", async () => {
    // Arrange
    giveVerifiedFactor();

    // Act
    renderTwoFactorSettings();

    // Assert
    expect(await screen.findByText(profileTexts.twoFactorOnText)).not.toBeNull();
    expect(getButton(profileTexts.turnOffTwoFactorButton)).not.toBeNull();
  });

  it("test_two_factor_settings_setup_removes_old_setup_and_shows_qr_code", async () => {
    // Arrange: a setup that was left half-way is still on the account.
    fakes.listFactors.mockResolvedValue(
      buildFactorList([buildTotpFactor(oldSetupFactorId, "unverified")]),
    );
    renderTwoFactorSettings();

    // Act
    await openSetup();

    // Assert
    expect(fakes.unenroll).toHaveBeenCalledExactlyOnceWith({
      factorId: oldSetupFactorId,
    });
    expect(fakes.enroll).toHaveBeenCalledExactlyOnceWith({ factorType: "totp" });
    const qrCodeImage = screen.getByAltText(profileTexts.twoFactorQrCodeAlt);
    expect(qrCodeImage.getAttribute("src")).toBe(
      `data:image/svg+xml;utf-8,${encodeURIComponent(inventedQrCode)}`,
    );
    const secretField = screen.getByLabelText<HTMLInputElement>(
      profileTexts.twoFactorSecretLabel,
    );
    expect(secretField.value).toBe(inventedSecret);
    expect(secretField.type).toBe("password");
    expect(document.activeElement?.id).toBe("two-factor-setup-code");
  });

  it("test_two_factor_settings_encodes_qr_code_without_prefix_too", async () => {
    // Arrange: a QR code that is only the SVG text.
    fakes.enroll.mockResolvedValue({
      data: {
        id: newFactorId,
        type: "totp",
        totp: { qr_code: inventedQrCode, secret: inventedSecret, uri: "x" },
      },
      error: null,
    });
    renderTwoFactorSettings();

    // Act
    await openSetup();

    // Assert
    expect(
      screen.getByAltText(profileTexts.twoFactorQrCodeAlt).getAttribute("src"),
    ).toBe(`data:image/svg+xml;utf-8,${encodeURIComponent(inventedQrCode)}`);
  });

  it("test_two_factor_settings_secret_button_shows_and_hides_key", async () => {
    // Arrange
    renderTwoFactorSettings();
    await openSetup();
    const secretField = screen.getByLabelText<HTMLInputElement>(
      profileTexts.twoFactorSecretLabel,
    );

    // Act and Assert
    fireEvent.click(getButton(profileTexts.showTwoFactorSecret));
    expect(secretField.type).toBe("text");
    fireEvent.click(getButton(profileTexts.hideTwoFactorSecret));
    expect(secretField.type).toBe("password");
    // The hint sits under the key field (spec.md §3.4).
    expectFieldStructure(secretField, { hintId: "two-factor-setup-key-hint" });
  });

  it("test_two_factor_settings_good_setup_code_turns_2fa_on", async () => {
    // Arrange: after the good code, the new factor is verified.
    renderTwoFactorSettings();
    await openSetup();
    giveVerifiedFactor();

    // Act
    submitCode("123456", profileTexts.confirmTwoFactorButton);

    // Assert
    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toBe(
        profileTexts.twoFactorTurnedOnText,
      );
      expect(screen.queryByText(profileTexts.twoFactorOnText)).not.toBeNull();
    });
    expect(fakes.verify).toHaveBeenCalledExactlyOnceWith({
      factorId: newFactorId,
      challengeId: testChallengeId,
      code: "123456",
    });
    expect(fakes.unenroll).not.toHaveBeenCalled();
  });

  it("test_two_factor_settings_uses_given_title_level", async () => {
    // Act: the admin 2FA page puts the title under its own h1.
    renderTwoFactorSettings({ titleLevel: "h2" });

    // Assert
    const title = await screen.findByRole("heading", {
      name: profileTexts.twoFactorTitle,
    });
    expect(title.tagName).toBe("H2");
  });

  it("test_two_factor_settings_calls_on_turned_on_after_good_code", async () => {
    // Arrange
    const onTurnedOn = vi.fn();
    renderTwoFactorSettings({ onTurnedOn });
    await openSetup();
    giveVerifiedFactor();
    expect(onTurnedOn).not.toHaveBeenCalled();

    // Act
    submitCode("123456", profileTexts.confirmTwoFactorButton);

    // Assert
    await waitFor(() => {
      expect(onTurnedOn).toHaveBeenCalledExactlyOnceWith();
    });
  });

  it("test_two_factor_settings_cancel_setup_removes_unverified_factor", async () => {
    // Arrange
    renderTwoFactorSettings();
    await openSetup();

    // Act
    fireEvent.click(getButton(profileTexts.cancelButton));

    // Assert
    await waitFor(() => {
      expect(fakes.unenroll).toHaveBeenCalledExactlyOnceWith({
        factorId: newFactorId,
      });
    });
    expect(screen.queryByAltText(profileTexts.twoFactorQrCodeAlt)).toBeNull();
    expect(screen.queryByText(profileTexts.twoFactorOffText)).not.toBeNull();
    expect(screen.getByRole("status").textContent).toBe("");
  });

  it("test_two_factor_settings_wrong_setup_code_shows_field_error", async () => {
    // Arrange
    fakes.verify.mockResolvedValue(buildAuthErrorAnswer(422));
    renderTwoFactorSettings();
    await openSetup();

    // Act
    submitCode("654321", profileTexts.confirmTwoFactorButton);

    // Assert
    await waitFor(() => {
      expect(
        document.getElementById("two-factor-setup-code-error")?.textContent,
      ).toBe(fieldErrorTexts.second_factor_code_wrong);
    });
    expect(screen.queryByText(profileTexts.twoFactorErrorTitle)).toBeNull();
    expect(screen.getByAltText(profileTexts.twoFactorQrCodeAlt)).not.toBeNull();
    // The error, then the hint, under the code input (spec.md §3.4).
    expectFieldStructure(
      screen.getByLabelText<HTMLInputElement>(profileTexts.twoFactorCodeLabel),
      { errorId: "two-factor-setup-code-error", hintId: "two-factor-setup-code-hint" },
    );
  });

  it("test_two_factor_settings_setup_check_error_shows_service_text", async () => {
    // Arrange: Supabase Auth fails while it checks the setup code.
    fakes.verify.mockResolvedValue(buildAuthErrorAnswer(500));
    renderTwoFactorSettings();
    await openSetup();

    // Act
    submitCode("123456", profileTexts.confirmTwoFactorButton);

    // Assert
    expect(await screen.findByText(errorTexts.service_unavailable)).not.toBeNull();
    expect(document.getElementById("two-factor-setup-code-error")).toBeNull();
  });

  it("test_two_factor_settings_turn_off_checks_code_then_removes_factor", async () => {
    // Arrange
    giveVerifiedFactor();
    renderTwoFactorSettings();
    fireEvent.click(await findButton(profileTexts.turnOffTwoFactorButton));
    fakes.listFactors.mockResolvedValue(buildFactorList([]));

    // Act
    submitCode("123456", profileTexts.turnOffTwoFactorButton);

    // Assert
    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toBe(
        profileTexts.twoFactorTurnedOffText,
      );
      expect(screen.queryByText(profileTexts.twoFactorOffText)).not.toBeNull();
    });
    expect(fakes.verify).toHaveBeenCalledExactlyOnceWith({
      factorId: testTotpFactorId,
      challengeId: testChallengeId,
      code: "123456",
    });
    expect(fakes.unenroll).toHaveBeenCalledExactlyOnceWith({
      factorId: testTotpFactorId,
    });
  });

  it("test_two_factor_settings_wrong_turn_off_code_keeps_factor", async () => {
    // Arrange
    giveVerifiedFactor();
    fakes.verify.mockResolvedValue(buildAuthErrorAnswer(422));
    renderTwoFactorSettings();
    fireEvent.click(await findButton(profileTexts.turnOffTwoFactorButton));

    // Act
    submitCode("654321", profileTexts.turnOffTwoFactorButton);

    // Assert
    await waitFor(() => {
      expect(
        document.getElementById("two-factor-turn-off-code-error")?.textContent,
      ).toBe(fieldErrorTexts.second_factor_code_wrong);
    });
    expect(fakes.unenroll).not.toHaveBeenCalled();
  });

  it("test_two_factor_settings_cancel_turn_off_keeps_factor", async () => {
    // Arrange
    giveVerifiedFactor();
    renderTwoFactorSettings();
    fireEvent.click(await findButton(profileTexts.turnOffTwoFactorButton));

    // Act
    fireEvent.click(getButton(profileTexts.cancelButton));

    // Assert
    expect(screen.queryByText(profileTexts.twoFactorOnText)).not.toBeNull();
    expect(fakes.verify).not.toHaveBeenCalled();
    expect(fakes.unenroll).not.toHaveBeenCalled();
  });

  it("test_two_factor_settings_load_error_shows_service_text", async () => {
    // Arrange
    fakes.listFactors.mockResolvedValue(buildAuthErrorAnswer(500));

    // Act
    renderTwoFactorSettings();

    // Assert
    expect(await screen.findByText(errorTexts.service_unavailable)).not.toBeNull();
    expect(screen.queryByText(profileTexts.twoFactorErrorTitle)).not.toBeNull();
  });

  it("test_two_factor_settings_setup_list_error_shows_service_text", async () => {
    // Arrange: the list works on load, then fails when the setup starts.
    renderTwoFactorSettings();
    const turnOnButton = await findButton(profileTexts.turnOnTwoFactorButton);
    fakes.listFactors.mockResolvedValue(buildAuthErrorAnswer(500));

    // Act
    fireEvent.click(turnOnButton);

    // Assert
    expect(await screen.findByText(errorTexts.service_unavailable)).not.toBeNull();
    expect(fakes.enroll).not.toHaveBeenCalled();
  });

  it("test_two_factor_settings_enroll_error_shows_service_text", async () => {
    // Arrange
    fakes.enroll.mockResolvedValue(buildAuthErrorAnswer(500));
    renderTwoFactorSettings();

    // Act
    fireEvent.click(await findButton(profileTexts.turnOnTwoFactorButton));

    // Assert
    expect(await screen.findByText(errorTexts.service_unavailable)).not.toBeNull();
    expect(screen.queryByAltText(profileTexts.twoFactorQrCodeAlt)).toBeNull();
  });

  it("test_two_factor_settings_remove_error_shows_service_text", async () => {
    // Arrange: the code is good, but the factor cannot be removed.
    giveVerifiedFactor();
    fakes.unenroll.mockResolvedValue(buildAuthErrorAnswer(500));
    renderTwoFactorSettings();
    fireEvent.click(await findButton(profileTexts.turnOffTwoFactorButton));

    // Act
    submitCode("123456", profileTexts.turnOffTwoFactorButton);

    // Assert
    expect(await screen.findByText(errorTexts.service_unavailable)).not.toBeNull();
    expect(screen.getByRole("status").textContent).toBe("");
  });

  // Status 0 is an error without an answer, as after the time limit (T-467).
  it("test_two_factor_settings_lost_setup_answer_is_no_wrong_code", async () => {
    // Arrange
    fakes.verify.mockResolvedValueOnce(buildAuthErrorAnswer(0));
    renderTwoFactorSettings();
    await openSetup();

    // Act
    submitCode("123456", profileTexts.confirmTwoFactorButton);

    // Assert
    expect(await screen.findByText(errorTexts.network_error)).not.toBeNull();
    expect(document.getElementById("two-factor-setup-code-error")).toBeNull();
    // The server has turned 2FA on, and the next try ends the setup.
    giveVerifiedFactor();
    submitCode("123456", profileTexts.confirmTwoFactorButton);
    await waitFor(() => {
      expect(screen.queryByText(profileTexts.twoFactorOnText)).not.toBeNull();
    });
  });

  it("test_two_factor_settings_cancel_removes_factor_after_lost_answer", async () => {
    // Arrange: the lost answer has turned 2FA on, so the server removes the
    // factor only for a refreshed session.
    fakes.unenroll.mockResolvedValueOnce(buildAuthErrorAnswer(422));
    renderTwoFactorSettings();
    await openSetup();

    // Act
    fireEvent.click(getButton(profileTexts.cancelButton));

    // Assert
    await waitFor(() => {
      expect(fakes.unenroll).toHaveBeenCalledTimes(2);
    });
    expect(fakes.refreshSession).toHaveBeenCalledTimes(1);
    expect(fakes.unenroll).toHaveBeenLastCalledWith({ factorId: newFactorId });
  });

  it("test_two_factor_settings_cancel_shows_the_state_of_the_server", async () => {
    // Arrange: nothing can be removed, and 2FA is on.
    fakes.unenroll.mockResolvedValue(buildAuthErrorAnswer(422));
    renderTwoFactorSettings();
    await openSetup();
    giveVerifiedFactor();

    // Act
    fireEvent.click(getButton(profileTexts.cancelButton));

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(profileTexts.twoFactorOnText)).not.toBeNull();
    });
  });

  it("test_two_factor_settings_lost_turn_off_answer_reads_the_state", async () => {
    // Arrange
    giveVerifiedFactor();
    fakes.unenroll.mockResolvedValue(buildAuthErrorAnswer(0));
    renderTwoFactorSettings();
    fireEvent.click(await findButton(profileTexts.turnOffTwoFactorButton));
    fakes.listFactors.mockResolvedValue(buildFactorList([]));

    // Act
    submitCode("123456", profileTexts.turnOffTwoFactorButton);

    // Assert
    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toBe(
        profileTexts.twoFactorTurnedOffText,
      );
    });
  });

  it("test_two_factor_settings_turn_off_again_without_factor_is_no_error", async () => {
    // Arrange: an earlier try has removed the factor.
    giveVerifiedFactor();
    fakes.challenge.mockResolvedValue(buildAuthErrorAnswer(404));
    renderTwoFactorSettings();
    fireEvent.click(await findButton(profileTexts.turnOffTwoFactorButton));
    fakes.listFactors.mockResolvedValue(buildFactorList([]));

    // Act
    submitCode("123456", profileTexts.turnOffTwoFactorButton);

    // Assert
    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toBe(
        profileTexts.twoFactorTurnedOffText,
      );
    });
    expect(document.getElementById("two-factor-turn-off-code-error")).toBeNull();
  });

  it("test_two_factor_settings_setup_stops_when_the_clean_up_is_cut_off", async () => {
    // Arrange
    fakes.listFactors.mockResolvedValue(
      buildFactorList([buildTotpFactor(oldSetupFactorId, "unverified")]),
    );
    fakes.unenroll.mockResolvedValue(buildAuthErrorAnswer(0));
    renderTwoFactorSettings();

    // Act
    fireEvent.click(await findButton(profileTexts.turnOnTwoFactorButton));

    // Assert
    expect(await screen.findByText(errorTexts.network_error)).not.toBeNull();
    expect(fakes.enroll).not.toHaveBeenCalled();
  });

  it("test_two_factor_settings_old_session_shows_network_text", async () => {
    // Arrange: the session cannot be refreshed before the code check.
    renderTwoFactorSettings();
    await openSetup();
    fakes.getSession.mockResolvedValue({
      data: { session: null },
      error: { status: 0, message: "Supabase message" },
    });

    // Act
    submitCode("123456", profileTexts.confirmTwoFactorButton);

    // Assert
    expect(await screen.findByText(errorTexts.network_error)).not.toBeNull();
    expect(fakes.challenge).not.toHaveBeenCalled();
  });

  it("test_two_factor_settings_unexpected_error_shows_error_title", async () => {
    // Arrange: the auth client throws instead of giving an error answer.
    fakes.listFactors.mockRejectedValue(new TypeError("Failed to fetch"));

    // Act
    renderTwoFactorSettings();

    // Assert
    expect(await screen.findByText(profileTexts.twoFactorErrorTitle)).not.toBeNull();
  });

  it("test_two_factor_settings_new_setup_hides_the_key_again", async () => {
    // Arrange: the user shows the key, then cancels the setup.
    renderTwoFactorSettings();
    await openSetup();
    const showButton = getButton(profileTexts.showTwoFactorSecret);
    expect(showButton.getAttribute("aria-controls")).toBe("two-factor-setup-key");
    fireEvent.click(showButton);
    fireEvent.click(getButton(profileTexts.cancelButton));

    // Act
    await openSetup();

    // Assert: hidden again, and the key is nowhere in the page as text.
    const secretField = screen.getByLabelText<HTMLInputElement>(
      profileTexts.twoFactorSecretLabel,
    );
    expect(secretField.type).toBe("password");
    expect(secretField.readOnly).toBe(true);
    expect(document.body.textContent).not.toContain(inventedSecret);
  });

  it("test_two_factor_settings_shows_setup_error_above_the_setup_text", async () => {
    // Arrange
    fakes.verify.mockResolvedValue(buildAuthErrorAnswer(422));
    renderTwoFactorSettings();
    await openSetup();

    // Act
    submitCode("654321", profileTexts.confirmTwoFactorButton);

    // Assert: the summary has the focus and is the first part, and the key
    // stays out of the error text.
    await waitFor(() => {
      expect(document.activeElement?.getAttribute("role")).toBe("alert");
    });
    const errorSummary = document.activeElement as HTMLElement;
    expect(
      errorSummary.compareDocumentPosition(
        screen.getByText(profileTexts.twoFactorSetupText),
      ),
    ).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(errorSummary.textContent).not.toContain(inventedSecret);
  });

  it("test_two_factor_settings_keeps_one_status_region_in_every_state", async () => {
    // Arrange: the region is there before the 2FA state is known.
    renderTwoFactorSettings();
    const statusRegion = document.querySelector(
      "section > [role='status']:last-child",
    );
    expect(statusRegion).not.toBeNull();

    // Act
    await openSetup();
    expect(screen.queryByRole("status")).toBe(statusRegion);
    giveVerifiedFactor();
    submitCode("123456", profileTexts.confirmTwoFactorButton);

    // Assert
    await waitFor(() => {
      expect(statusRegion?.textContent).toBe(profileTexts.twoFactorTurnedOnText);
    });
    expect(screen.queryAllByText(profileTexts.twoFactorTurnedOnText)).toHaveLength(1);
    expect(statusRegion?.querySelector("svg")?.getAttribute("aria-hidden")).toBe(
      "true",
    );
  });

  it("test_two_factor_settings_only_turn_off_submit_is_filled_red", async () => {
    // Arrange
    giveVerifiedFactor();
    renderTwoFactorSettings();
    const openButton = await findButton(profileTexts.turnOffTwoFactorButton);
    expect(openButton.className).not.toContain("destructive");

    // Act
    fireEvent.click(openButton);

    // Assert
    const submitButton = getButton(profileTexts.turnOffTwoFactorButton);
    expect(submitButton.type).toBe("submit");
    expect(submitButton.className).toContain("active:bg-destructive-pressed");
    expect(getButton(profileTexts.cancelButton).className).not.toContain(
      "destructive",
    );
  });

  it("test_two_factor_settings_sends_code_once_while_check_runs", async () => {
    // Arrange: Supabase Auth does not answer the code check.
    giveVerifiedFactor();
    fakes.verify.mockReturnValue(new Promise(() => {}));
    renderTwoFactorSettings();
    fireEvent.click(await findButton(profileTexts.turnOffTwoFactorButton));
    submitCode("123456", profileTexts.turnOffTwoFactorButton);
    await waitFor(() => {
      expect(fakes.verify).toHaveBeenCalledTimes(1);
    });

    // Act
    fireEvent.click(getButton(profileTexts.turnOffTwoFactorButton));
    await new Promise((resolve) => setTimeout(resolve, 20));

    // Assert
    expect(fakes.challenge).toHaveBeenCalledTimes(1);
    expect(getButton(profileTexts.cancelButton).disabled).toBe(true);
  });
});

/** Say which secrets of the setup are in the document, also hidden ones. */
function findSetupSecrets(): string[] {
  const fieldValues = [...document.querySelectorAll("input")].map(
    ({ value }) => value,
  );
  return [
    ...(document.querySelector("img") === null ? [] : ["QR code"]),
    ...(fieldValues.includes(inventedSecret) ? ["key"] : []),
  ];
}

describe("TwoFactorSettings when the page is left (MEMORY K-137)", () => {
  it("test_leaving_the_setup_removes_key_and_qr_code_and_shows_start", async () => {
    const setPageMode = renderTwoFactorSettings();
    await openSetup();
    fireEvent.click(getButton(profileTexts.showTwoFactorSecret));
    expect(findSetupSecrets()).toEqual(["QR code", "key"]);

    setPageMode("hidden");

    await waitFor(() => expect(findSetupSecrets()).toEqual([]));
    // Only this device forgets it; the next start removes the old factor.
    expect(fakes.unenroll).not.toHaveBeenCalled();
    setPageMode("visible");
    expect((await findButton(profileTexts.turnOnTwoFactorButton)).disabled).toBe(
      false,
    );
    fakes.listFactors.mockResolvedValue(
      buildFactorList([buildTotpFactor(newFactorId, "unverified")]),
    );
    await openSetup();
    expect(fakes.unenroll).toHaveBeenCalledExactlyOnceWith({
      factorId: newFactorId,
    });
  });

  it("test_setup_answer_after_leaving_is_not_shown", async () => {
    const enrollAnswer = await fakes.enroll();
    fakes.enroll.mockClear();
    let sendAnswer: (answer: unknown) => void = () => {};
    fakes.enroll.mockReturnValue(
      new Promise((resolve) => {
        sendAnswer = resolve;
      }),
    );
    const setPageMode = renderTwoFactorSettings();
    fireEvent.click(await findButton(profileTexts.turnOnTwoFactorButton));
    await waitFor(() => expect(fakes.enroll).toHaveBeenCalled());

    setPageMode("hidden");
    await act(async () => sendAnswer(enrollAnswer));

    expect(findSetupSecrets()).toEqual([]);
    await act(async () => setPageMode("visible"));
    expect(findSetupSecrets()).toEqual([]);
    expect(
      getButton(profileTexts.turnOnTwoFactorButton).getAttribute("aria-busy"),
    ).not.toBe("true");
  });

  it("test_setup_stays_when_the_user_changes_to_another_browser_tab", async () => {
    renderTwoFactorSettings();
    await openSetup();

    // The user opens the authenticator app or another tab.
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
      window.dispatchEvent(new Event("blur"));
    });

    expect(findSetupSecrets()).toEqual(["QR code", "key"]);
  });

  it("test_setup_is_gone_when_the_browser_leaves_the_app", async () => {
    renderTwoFactorSettings();
    await openSetup();

    act(() => {
      window.dispatchEvent(new Event("pagehide"));
    });

    expect(findSetupSecrets()).toEqual([]);
  });

  it("test_running_confirmation_ends_when_the_setup_is_left", async () => {
    let sendAnswer: () => void = () => {};
    fakes.verify.mockReturnValue(
      new Promise((resolve) => {
        sendAnswer = () =>
          resolve({ data: { access_token: "invented-token" }, error: null });
      }),
    );
    const setPageMode = renderTwoFactorSettings();
    await openSetup();
    submitCode("123456", profileTexts.confirmTwoFactorButton);
    await waitFor(() => expect(fakes.verify).toHaveBeenCalled());

    setPageMode("hidden");
    await waitFor(() => expect(findSetupSecrets()).toEqual([]));
    setPageMode("visible");

    // A new start now would remove the factor that the server confirms.
    const startButton = await findButton(profileTexts.turnOnTwoFactorButton);
    expect(startButton.getAttribute("aria-busy")).toBe("true");
    giveVerifiedFactor();
    await act(async () => sendAnswer());
    expect(await screen.findByText(profileTexts.twoFactorOnText)).not.toBeNull();
    expect(fakes.unenroll).not.toHaveBeenCalled();
  });

  it("test_turn_off_code_is_gone_when_the_page_is_left", async () => {
    giveVerifiedFactor();
    fakes.verify.mockResolvedValue(buildAuthErrorAnswer(500));
    const setPageMode = renderTwoFactorSettings();
    fireEvent.click(await findButton(profileTexts.turnOffTwoFactorButton));
    submitCode("482913", profileTexts.turnOffTwoFactorButton);
    await screen.findByText(profileTexts.twoFactorErrorTitle);
    const codeField = screen.getByLabelText(profileTexts.twoFactorCodeLabel);
    expect(codeField).toHaveProperty("value", "482913");

    setPageMode("hidden");

    expect(codeField).toHaveProperty("value", "");
  });
});
