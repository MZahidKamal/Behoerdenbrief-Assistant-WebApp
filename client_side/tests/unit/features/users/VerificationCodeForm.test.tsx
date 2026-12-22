/**
 * Component tests for the verification code form (SCREENS S-05,
 * UI_DESIGN §11, §12). The form reads its texts with next-intl and sends
 * with TanStack Query, so each test renders it inside both providers
 * with the real message files. The API client is mocked at the
 * `lib/api/client.ts` level (ARCHITECTURE §9.3).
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
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { VerificationCodeForm } from "@/features/users/components/VerificationCodeForm";
import {
  forgetRegistrationEmail,
  readRegistrationEmail,
  rememberRegistrationEmail,
} from "@/features/users/registration-email-store";
import type { SupportedLocale } from "@/i18n/locale-settings";
import { ApiError, type ApiFieldError } from "@/lib/api/client";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { expectFieldStructure } from "@/tests/support/field-structure";
import { submitInBrowserOrder } from "@/tests/support/submit-in-browser-order";

// The mocked typed request. vi.hoisted makes it exist before the
// vi.mock factory runs.
const fakeApiClient = vi.hoisted(() => ({ requestApi: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// Short names for the English texts the tests look for.
const verificationTexts = englishMessages.verificationCode;
const fieldErrorTexts = englishMessages.fieldErrors;
const errorTexts = englishMessages.errors;

// The API paths of the two requests.
const verifyPath = "/api/v1/registrations/verify";
const resendPath = "/api/v1/registrations/verification-code";

// An invented email.
const testEmail = "rahim@example.com";

/**
 * Render the verification code form.
 *
 * @param locale - The UI language; English by default.
 * @param resendWaitSeconds - The wait time after "Send code again".
 */
function renderVerificationForm(
  locale: SupportedLocale = "en",
  resendWaitSeconds?: number,
) {
  const queryClient = new QueryClient();
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <VerificationCodeForm resendWaitSeconds={resendWaitSeconds} />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

/**
 * Type a value into the text field with the given label.
 *
 * @param labelText - The visible label of the field.
 * @param value - The text to type.
 */
function typeIntoField(labelText: string, value: string) {
  // The field must exist; a missing field fails on this assert.
  const field = screen.queryByLabelText(labelText);
  expect(field).not.toBeNull();
  fireEvent.change(field as HTMLElement, {
    target: { value },
  });
}

/** Press the submit button. */
function submitForm() {
  fireEvent.click(
    screen.getByRole("button", { name: verificationTexts.submit }),
  );
}

/** Press "Send code again". */
function pressResendButton() {
  fireEvent.click(
    screen.getByRole("button", { name: verificationTexts.resendButton }),
  );
}

/**
 * Build an ApiError of the code check or the resend endpoint.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param fieldErrors - The `errors` list; empty by default.
 * @returns The error.
 */
function buildApiError(
  status: number,
  code: string,
  fieldErrors: ApiFieldError[] = [],
): ApiError {
  return new ApiError({
    status,
    code,
    title: "Request failed",
    detail: null,
    instance: verifyPath,
    fieldErrors,
  });
}

/**
 * Find the alert that holds the given title.
 *
 * @param titleText - The visible title of the alert.
 * @returns The alert element.
 */
async function findAlert(titleText: string): Promise<HTMLElement> {
  const alertTitle = await screen.findByText(titleText);
  const alertElement = alertTitle.closest<HTMLElement>('[data-slot="alert"]');
  if (alertElement === null) {
    throw new Error("The title is not inside an alert.");
  }
  return alertElement;
}

/**
 * Give the button with the given name as a button element.
 *
 * @param buttonName - The accessible name of the button.
 * @returns The button element.
 */
function getButton(buttonName: string): HTMLButtonElement {
  // The button must exist; a missing button fails on this assert.
  const button = screen.queryByRole("button", { name: buttonName });
  expect(button).not.toBeNull();
  return button as HTMLButtonElement;
}

/** Wait until the neutral resend notice shows; it fails on its assert. */
async function waitForResendNotice(): Promise<void> {
  await waitFor(() =>
    expect(
      screen.queryByText(verificationTexts.resendNoticeText),
    ).not.toBeNull(),
  );
}

/**
 * Give the lead text under the title; it fails on its own assert when the
 * title has no paragraph after it.
 *
 * @returns The lead paragraph.
 */
function getLeadText(): HTMLElement {
  const leadText = screen.getByRole("heading", { level: 1 }).nextElementSibling;
  expect(leadText?.tagName).toBe("P");
  return leadText as HTMLElement;
}

describe("VerificationCodeForm", () => {
  it("test_render_verification_form_uses_44px_lg_submit_button", () => {
    // Act
    renderVerificationForm();

    // Assert: the full-width main button of an auth page is size lg
    // (Design System v2.1 spec.md §3.5).
    const submitButton = document.querySelector("button[type='submit']");
    expect(Array.from(submitButton?.classList ?? [])).toContain("min-h-11");
  });

  beforeEach(() => {
    fakeApiClient.requestApi.mockReset();
    fakeApiClient.requestApi.mockImplementation((path: string) =>
      Promise.resolve(
        path === verifyPath ? { account_status: "verified" } : undefined,
      ),
    );
    forgetRegistrationEmail();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("test_render_verification_form_shows_email_text_when_email_remembered", () => {
    // Arrange
    rememberRegistrationEmail(testEmail);

    // Act
    renderVerificationForm();

    // Assert
    // The email sits in its own element, so the lead text is read whole.
    expect(getLeadText().textContent).toBe(`We sent a code to ${testEmail}.`);
    expect(screen.queryByLabelText(verificationTexts.emailLabel)).toBeNull();
  });

  it("test_render_verification_form_shows_email_field_when_email_missing", () => {
    // Act
    renderVerificationForm();

    // Assert
    expect(
      screen.queryByLabelText(verificationTexts.emailLabel),
    ).not.toBeNull();
    expect(screen.getByText(verificationTexts.emailNeededText)).toBeDefined();
  });

  it("test_render_verification_form_shows_bengali_texts_when_locale_is_bn", () => {
    // Act
    renderVerificationForm("bn");

    // Assert
    expect(
      screen.getByRole("heading", {
        name: bengaliMessages.verificationCode.title,
      }),
    ).toBeDefined();
    expect(
      screen.getByRole("button", {
        name: bengaliMessages.verificationCode.submit,
      }),
    ).toBeDefined();
  });

  it("test_render_verification_form_wraps_last_title_word_in_em", () => {
    // Act
    renderVerificationForm();

    // Assert: "email" is the accent word; the heading stays one text
    // (DESIGN_HANDOFF §5 "Rules to come").
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.textContent).toBe(verificationTexts.title);
    const accentElements = heading.querySelectorAll("em");
    expect(accentElements).toHaveLength(1);
    expect(accentElements[0].textContent).toBe("email");
    expect(Array.from(accentElements[0].classList)).toContain("accent-word");
  });

  it("test_render_verification_form_in_bengali_puts_last_word_in_em", () => {
    // Act
    renderVerificationForm("bn");

    // Assert: the last word after the last space (S-05 v1.1 spec.md §2).
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.textContent).toBe(bengaliMessages.verificationCode.title);
    const accentElements = heading.querySelectorAll("em");
    expect(accentElements).toHaveLength(1);
    expect(accentElements[0].textContent).toBe("করুন");
  });

  it("test_render_verification_form_sets_email_apart_in_lead_text", () => {
    // Arrange
    rememberRegistrationEmail(testEmail);

    // Act
    renderVerificationForm();

    // Assert: the lead text is --muted-foreground, the email --foreground
    // with weight 500 (S-05 v1.1 spec.md §2).
    const leadText = getLeadText();
    expect(Array.from(leadText.classList)).toContain("text-muted-foreground");
    const emailElements = leadText.querySelectorAll("strong");
    expect(emailElements).toHaveLength(1);
    expect(emailElements[0].textContent).toBe(testEmail);
    expect(Array.from(emailElements[0].classList)).toEqual(
      expect.arrayContaining(["font-medium", "text-foreground"]),
    );
  });

  it("test_render_verification_form_lead_reads_full_sentence_with_email", () => {
    // Arrange
    rememberRegistrationEmail(testEmail);

    // Act
    renderVerificationForm("bn");

    // Assert: the rich tag only marks the address; the sentence with the
    // address stays one text (MEMORY D-314 P2).
    expect(getLeadText().textContent).toBe(
      `আমরা ${testEmail} ঠিকানায় একটি কোড পাঠিয়েছি।`,
    );
  });

  it("test_render_verification_form_submit_button_has_the_light_sweep", () => {
    // Act
    renderVerificationForm();

    // Assert: the sweep of S-05 v1.1 design.html `btn-sweep`.
    const submitButton = document.querySelector("button[type='submit']");
    expect(Array.from(submitButton?.classList ?? [])).toContain("btn-sweep");
  });

  it("test_submit_button_shows_arrow_icon_after_text_when_idle", () => {
    // Act
    renderVerificationForm();

    // Assert: the arrow-right icon after the text, hidden from screen
    // readers (S-05 v1.1 design.html).
    const submitButton = getButton(verificationTexts.submit);
    const arrowIcon = submitButton.lastElementChild;
    expect(arrowIcon?.tagName.toLowerCase()).toBe("svg");
    expect(arrowIcon?.getAttribute("data-icon")).toBe("inline-end");
    expect(arrowIcon?.getAttribute("aria-hidden")).toBe("true");
  });

  it("test_code_input_has_digit_pattern", () => {
    // Act
    renderVerificationForm();

    // Assert: digits only on phone keyboards (S-05 v1.1 spec.md §2).
    const codeInput = screen.getByLabelText(verificationTexts.codeLabel);
    expect(codeInput.getAttribute("pattern")).toBe("[0-9]*");
  });

  it("test_code_input_digits_use_weight_400", () => {
    // Act
    renderVerificationForm();

    // Assert: Geist Mono has no weight 300 (S-05 v1.2 spec.md §2), so the
    // light weight of Input is replaced.
    const codeInput = screen.getByLabelText(verificationTexts.codeLabel);
    const codeInputClassNames = Array.from(codeInput.classList);
    expect(codeInputClassNames).toContain("font-normal");
    expect(codeInputClassNames).not.toContain("font-light");
  });

  it("test_success_view_wraps_last_title_word_in_em", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert
    await findAlert(verificationTexts.successTitle);
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.textContent).toBe(verificationTexts.title);
    expect(heading.querySelector("em")?.textContent).toBe("email");
  });

  it("test_success_login_link_uses_accent_link_look", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert: the shared link look, 44px on touch screens (S-05 v1.1
    // design.html `link-accent tap-target`).
    await findAlert(verificationTexts.successTitle);
    const loginLink = screen.getByRole("link", {
      name: verificationTexts.loginLink,
    });
    expect(Array.from(loginLink.classList)).toEqual(
      expect.arrayContaining(["text-accent-text", "underline", "tap-target"]),
    );
  });

  it("test_resend_notice_fills_status_region_present_before_resend", async () => {
    // Arrange: the empty status region is in the page before the resend,
    // so a screen reader announces the text set into it (MEMORY D-314 P1 B).
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    const statusRegion = screen.getByRole("status");
    expect(statusRegion.textContent).toBe("");

    // Act
    pressResendButton();

    // Assert: the same region now holds the note.
    await waitForResendNotice();
    expect(screen.getByRole("status")).toBe(statusRegion);
    expect(statusRegion.textContent).toBe(verificationTexts.resendNoticeText);
  });

  it("test_submit_verification_form_shows_summary_when_code_not_six_digits", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "123");

    // Act
    submitForm();

    // Assert
    const errorSummary = await findAlert(verificationTexts.errorSummaryTitle);
    expect(errorSummary.getAttribute("role")).toBe("alert");
    expect(errorSummary.textContent).toContain(
      `${verificationTexts.codeLabel}: ${fieldErrorTexts.six_digits_required}`,
    );
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_submit_verification_form_moves_focus_to_summary_when_code_invalid", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();

    // Act
    submitForm();

    // Assert
    const errorSummary = await findAlert(verificationTexts.errorSummaryTitle);
    await waitFor(() => expect(document.activeElement).toBe(errorSummary));
  });

  it("test_submit_verification_form_focuses_summary_on_first_failed_submit", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();

    // Act: the browser order sends the errors one render after onInvalid.
    await submitInBrowserOrder(getButton(verificationTexts.submit));

    // Assert: one check without retry, so the render order counts.
    const summaryTitle = screen.queryByText(verificationTexts.errorSummaryTitle);
    expect(summaryTitle).not.toBeNull();
    const errorSummary = (summaryTitle as HTMLElement).closest(
      '[data-slot="alert"]',
    );
    expect(document.activeElement).toBe(errorSummary);
  });

  it("test_type_verification_code_keeps_focus_after_failed_submit", async () => {
    // Arrange: no remembered email, so the summary keeps the email error
    // after the code is fixed; a failed submit moved the focus to it.
    renderVerificationForm();
    submitForm();
    const errorSummary = await findAlert(verificationTexts.errorSummaryTitle);
    await waitFor(() => expect(document.activeElement).toBe(errorSummary));
    expect(errorSummary.querySelectorAll("li")).toHaveLength(2);
    const codeField = screen.getByLabelText(verificationTexts.codeLabel);
    codeField.focus();

    // Act: a valid code removes one error from the summary.
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Assert: the focus stays in the field the user types in.
    await waitFor(() =>
      expect(errorSummary.querySelectorAll("li")).toHaveLength(1),
    );
    expect(document.activeElement).toBe(codeField);
  });

  it("test_submit_verification_form_sends_email_and_code_when_values_valid", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert
    await waitFor(() =>
      expect(fakeApiClient.requestApi).toHaveBeenCalledWith(verifyPath, {
        method: "POST",
        body: { email: testEmail, code: "482913" },
      }),
    );
  });

  it("test_submit_verification_form_sends_typed_email_when_email_missing", async () => {
    // Arrange
    renderVerificationForm();
    typeIntoField(verificationTexts.emailLabel, ` ${testEmail} `);
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert
    await waitFor(() =>
      expect(fakeApiClient.requestApi).toHaveBeenCalledWith(verifyPath, {
        method: "POST",
        body: { email: testEmail, code: "482913" },
      }),
    );
  });

  it("test_submit_verification_form_shows_success_and_forgets_email_on_200", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert
    const successAlert = await findAlert(verificationTexts.successTitle);
    expect(successAlert.textContent).toContain(verificationTexts.successText);
    expect(
      screen.getByRole("link", { name: verificationTexts.loginLink }),
    ).toHaveProperty("pathname", "/login");
    expect(screen.queryByLabelText(verificationTexts.codeLabel)).toBeNull();
    expect(readRegistrationEmail()).toBeNull();
  });

  it("test_submit_verification_form_moves_focus_to_success_alert_on_200", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert
    const successAlert = await findAlert(verificationTexts.successTitle);
    await waitFor(() => expect(document.activeElement).toBe(successAlert));
  });

  it("test_submit_verification_form_gives_status_role_to_success_alert", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert: a focused success alert is a status (S-05 v1.2 spec.md §3);
    // it takes the focus, but not by Tab.
    const successAlert = await findAlert(verificationTexts.successTitle);
    expect(successAlert.getAttribute("role")).toBe("status");
    expect(successAlert.getAttribute("tabindex")).toBe("-1");
  });

  it("test_submit_verification_form_shows_code_error_when_status_is_400", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildApiError(400, "invalid_verification_code"),
    );
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert
    const apiErrorAlert = await findAlert(verificationTexts.apiErrorTitle);
    expect(apiErrorAlert.getAttribute("role")).toBe("alert");
    expect(
      screen.getAllByText(errorTexts.invalid_verification_code),
    ).toHaveLength(1);
  });

  it("test_submit_verification_form_shows_field_error_when_server_sends_422", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildApiError(422, "validation_failed", [
        { pointer: "/code", code: "invalid_format", detail: "Wrong format." },
      ]),
    );
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert
    const errorSummary = await findAlert(verificationTexts.errorSummaryTitle);
    expect(errorSummary.textContent).toContain(
      `${verificationTexts.codeLabel}: ${fieldErrorTexts.six_digits_required}`,
    );
    expect(document.getElementById("verification-code-error")?.textContent).toBe(
      fieldErrorTexts.six_digits_required,
    );
    expect(screen.queryByText(verificationTexts.apiErrorTitle)).toBeNull();
  });

  it("test_submit_verification_form_shows_general_alert_when_status_is_429", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(buildApiError(429, "rate_limited"));
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert
    const apiErrorAlert = await findAlert(verificationTexts.apiErrorTitle);
    expect(apiErrorAlert.textContent).toContain(errorTexts.rate_limited);
  });

  it("test_resend_code_sends_remembered_email_when_button_pressed", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();

    // Act
    pressResendButton();

    // Assert
    await waitFor(() =>
      expect(fakeApiClient.requestApi).toHaveBeenCalledWith(resendPath, {
        method: "POST",
        body: { email: testEmail },
      }),
    );
  });

  it("test_resend_code_shows_neutral_notice_when_status_is_202", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();

    // Act
    pressResendButton();

    // Assert
    await waitForResendNotice();
    const noticeText = screen.queryByText(verificationTexts.resendNoticeText);
    expect(noticeText).not.toBeNull();
    expect(
      (noticeText as HTMLElement).closest('[role="status"]'),
    ).not.toBeNull();
  });

  it("test_resend_code_disables_button_with_countdown_after_202", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();

    // Act
    pressResendButton();

    // Assert
    await waitForResendNotice();
    expect(getButton("Send code again (60 s)").disabled).toBe(true);
  });

  it("test_resend_code_moves_focus_to_code_field_after_202", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();

    // Act
    pressResendButton();

    // Assert: the waiting button is disabled, so the focus moves to the
    // code field (DESIGN_HANDOFF §5 "Rules to come"; spec.md §3).
    await waitForResendNotice();
    expect(document.activeElement).toBe(
      screen.getByLabelText(verificationTexts.codeLabel),
    );
  });

  it("test_resend_code_focuses_code_field_when_email_missing", async () => {
    // Arrange
    renderVerificationForm();
    typeIntoField(verificationTexts.emailLabel, testEmail);

    // Act
    pressResendButton();

    // Assert: also with the email field, the code field takes the focus
    // (MEMORY D-314 P3 A).
    await waitForResendNotice();
    expect(document.activeElement).toBe(
      screen.getByLabelText(verificationTexts.codeLabel),
    );
  });

  it("test_resend_countdown_button_keeps_subtle_foreground_text", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();

    // Act
    pressResendButton();

    // Assert: the waiting button keeps --subtle-foreground, as S-05 v1.1
    // spec.md §2 says; the page file wins over the --disabled-foreground
    // of Design System v2.2 (MEMORY D-305 Q9).
    await waitForResendNotice();
    const buttonClassNames = Array.from(
      getButton("Send code again (60 s)").classList,
    );
    expect(buttonClassNames).toContain(
      "data-disabled:not-aria-busy:text-subtle-foreground",
    );
    expect(buttonClassNames).not.toContain(
      "data-disabled:not-aria-busy:text-disabled-foreground",
    );
  });

  it("test_resend_code_enables_button_again_when_countdown_ends", async () => {
    // Arrange
    vi.useFakeTimers({ shouldAdvanceTime: true });
    rememberRegistrationEmail(testEmail);
    renderVerificationForm("en", 2);
    pressResendButton();
    await waitForResendNotice();
    expect(getButton("Send code again (2 s)").disabled).toBe(true);

    // Act
    for (let secondNumber = 0; secondNumber < 2; secondNumber += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
    }

    // Assert
    expect(getButton(verificationTexts.resendButton).disabled).toBe(false);
  });

  it("test_resend_code_shows_email_error_without_request_when_email_invalid", async () => {
    // Arrange
    renderVerificationForm();
    typeIntoField(verificationTexts.emailLabel, "not-an-email");

    // Act
    pressResendButton();

    // Assert
    await waitFor(() =>
      expect(screen.queryByText(fieldErrorTexts.invalid_format)).not.toBeNull(),
    );
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByLabelText(verificationTexts.emailLabel),
      ),
    );
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_submit_verification_form_shows_format_text_when_code_has_no_text", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildApiError(422, "validation_failed", [
        { pointer: "/email", code: "not_a_known_code", detail: "Unknown." },
      ]),
    );
    renderVerificationForm();
    typeIntoField(verificationTexts.emailLabel, testEmail);
    typeIntoField(verificationTexts.codeLabel, "482913");

    // Act
    submitForm();

    // Assert
    const errorSummary = await findAlert(verificationTexts.errorSummaryTitle);
    expect(errorSummary.textContent).toContain(
      `${verificationTexts.emailLabel}: ${fieldErrorTexts.invalid_format}`,
    );
  });

  it("test_resend_code_sends_typed_email_when_email_missing", async () => {
    // Arrange
    renderVerificationForm();
    typeIntoField(verificationTexts.emailLabel, ` ${testEmail} `);

    // Act
    pressResendButton();

    // Assert
    await waitFor(() =>
      expect(fakeApiClient.requestApi).toHaveBeenCalledWith(resendPath, {
        method: "POST",
        body: { email: testEmail },
      }),
    );
  });

  it("test_resend_code_shows_general_alert_when_status_is_429", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(buildApiError(429, "rate_limited"));
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();

    // Act
    pressResendButton();

    // Assert
    const apiErrorAlert = await findAlert(verificationTexts.apiErrorTitle);
    expect(apiErrorAlert.textContent).toContain(errorTexts.rate_limited);
    expect(screen.queryByText(verificationTexts.resendNoticeText)).toBeNull();
  });

  it("test_resend_code_hides_verify_error_when_resend_starts", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValueOnce(
      buildApiError(400, "invalid_verification_code"),
    );
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    typeIntoField(verificationTexts.codeLabel, "482913");
    submitForm();
    await screen.findByText(errorTexts.invalid_verification_code);

    // Act
    pressResendButton();

    // Assert
    await waitForResendNotice();
    expect(screen.queryByText(errorTexts.invalid_verification_code)).toBeNull();
  });

  it("test_code_input_has_numeric_mode_and_one_time_code_autocomplete", () => {
    // Act
    renderVerificationForm();

    // Assert
    const codeInput = screen.getByLabelText(verificationTexts.codeLabel);
    expect(codeInput.getAttribute("inputmode")).toBe("numeric");
    expect(codeInput.getAttribute("autocomplete")).toBe("one-time-code");
    expect(codeInput.getAttribute("maxlength")).toBe("6");
  });

  it("test_code_field_sets_aria_invalid_and_describedby_when_error_shown", async () => {
    // Arrange
    rememberRegistrationEmail(testEmail);
    renderVerificationForm();
    const codeInput = screen.getByLabelText(verificationTexts.codeLabel);
    expect(codeInput.getAttribute("aria-invalid")).toBeNull();
    expect(codeInput.getAttribute("aria-describedby")).toBe(
      "verification-code-hint",
    );

    // Act
    submitForm();

    // Assert
    await findAlert(verificationTexts.errorSummaryTitle);
    expect(codeInput.getAttribute("aria-invalid")).toBe("true");
    // Input, then the error and the hint (Design System v2.1 spec.md §3.4).
    expectFieldStructure(codeInput, {
      errorId: "verification-code-error",
      hintId: "verification-code-hint",
    });
  });
});
