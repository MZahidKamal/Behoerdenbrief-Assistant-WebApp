/**
 * Component tests for the request form of the password reset (SCREENS
 * S-06; SECURITY §4.1; UI_DESIGN §11). The form reads its texts with
 * next-intl and sends with TanStack Query, so each test renders it inside
 * both providers with the real message files. The API client is a fake,
 * so no network call is made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PasswordResetRequestForm } from "@/features/users/components/PasswordResetRequestForm";
import type { SupportedLocale } from "@/i18n/locale-settings";
import { ApiError } from "@/lib/api/client";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { submitInBrowserOrder } from "@/tests/support/submit-in-browser-order";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// Short names for the English texts the tests look for.
const passwordResetTexts = englishMessages.passwordReset;
const fieldErrorTexts = englishMessages.fieldErrors;
const errorTexts = englishMessages.errors;

// An invented email.
const testEmail = "rahim@example.com";

/**
 * Build an ApiError of `POST /api/v1/password-resets`.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @returns The error.
 */
function buildPasswordResetError(status: number, code: string): ApiError {
  return new ApiError({
    status,
    code,
    title: "Request failed",
    detail: null,
    instance: "/api/v1/password-resets",
    fieldErrors: [],
  });
}

/**
 * Render the request form.
 *
 * @param locale - The UI language; English by default.
 */
function renderRequestForm(locale: SupportedLocale = "en") {
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={new QueryClient()}>
        <PasswordResetRequestForm />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

/**
 * Give the email field; a missing field fails the assert.
 *
 * @returns The input element.
 */
function getEmailField(): HTMLInputElement {
  const field = screen.queryByLabelText(passwordResetTexts.emailLabel);
  expect(field).not.toBeNull();
  return field as HTMLInputElement;
}

/**
 * Give the submit button; a missing button fails the assert.
 *
 * @returns The button element.
 */
function getSubmitButton(): HTMLButtonElement {
  const button = screen.queryByRole("button", {
    name: passwordResetTexts.requestSubmit,
  });
  expect(button).not.toBeNull();
  return button as HTMLButtonElement;
}

/**
 * Type an email and press the submit button.
 *
 * @param email - The email to type.
 */
function submitEmail(email: string) {
  fireEvent.change(getEmailField(), { target: { value: email } });
  fireEvent.click(getSubmitButton());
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
  // The API answers `202` without a body.
  fakeApiClient.requestApi.mockResolvedValue(undefined);
});

describe("PasswordResetRequestForm", () => {
  it("test_render_request_form_uses_44px_lg_submit_button", () => {
    // Act
    renderRequestForm();

    // Assert: the full-width main button of an auth page is size lg
    // (Design System v2.1 spec.md §3.5).
    const submitButton = document.querySelector("button[type='submit']");
    expect(Array.from(submitButton?.classList ?? [])).toContain("min-h-11");
  });

  it("test_request_form_sends_the_trimmed_email_to_post_password_resets", async () => {
    // Arrange
    renderRequestForm();

    // Act
    submitEmail(` ${testEmail} `);

    // Assert
    await waitFor(() =>
      expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1),
    );
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith(
      "/api/v1/password-resets",
      { method: "POST", body: { email: testEmail } },
    );
  });

  it("test_request_form_shows_the_same_notice_after_202_with_focus", async () => {
    // Arrange
    renderRequestForm();

    // Act
    submitEmail(testEmail);

    // Assert: the notice replaces the form and takes the focus.
    await waitForText(passwordResetTexts.requestSentTitle);
    const requestSentAlert = getAlert(passwordResetTexts.requestSentTitle);
    expect(requestSentAlert.textContent).toContain(
      passwordResetTexts.requestSentText,
    );
    await waitFor(() => expect(document.activeElement).toBe(requestSentAlert));
    expect(screen.queryByLabelText(passwordResetTexts.emailLabel)).toBeNull();
    expect(
      screen.queryByRole("link", { name: passwordResetTexts.backToLoginLink }),
    ).not.toBeNull();
  });

  it("test_request_form_never_shows_the_email_in_the_notice", async () => {
    // Arrange
    renderRequestForm();

    // Act
    submitEmail(testEmail);

    // Assert
    await waitForText(passwordResetTexts.requestSentTitle);
    expect(document.body.textContent).not.toContain(testEmail);
  });

  it("test_request_form_focuses_the_error_summary_once_per_failed_submit", async () => {
    // Arrange
    renderRequestForm();

    // Act: the browser order sends the errors one render after onInvalid.
    await submitInBrowserOrder(getSubmitButton());

    // Assert: one check without retry, so the render order counts.
    const errorSummary = getAlert(passwordResetTexts.errorSummaryTitle);
    expect(document.activeElement).toBe(errorSummary);
    expect(errorSummary.textContent).toContain(
      `${passwordResetTexts.emailLabel}: ${fieldErrorTexts.required}`,
    );
  });

  it("test_request_form_sends_nothing_when_the_email_is_invalid", async () => {
    // Arrange
    renderRequestForm();

    // Act
    submitEmail("not-an-email");

    // Assert
    await waitForText(fieldErrorTexts.invalid_format);
    const emailField = getEmailField();
    expect(emailField.getAttribute("aria-invalid")).toBe("true");
    expect(emailField.getAttribute("aria-describedby")).toBe(
      "password-reset-email-error",
    );
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_request_form_shows_only_the_rate_limit_text_on_429", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildPasswordResetError(429, "rate_limited"),
    );
    renderRequestForm();

    // Act
    submitEmail(testEmail);

    // Assert: the rate limit text, and no notice.
    await waitForText(errorTexts.rate_limited);
    const apiErrorAlert = getAlert(passwordResetTexts.apiErrorTitle);
    expect(apiErrorAlert.textContent).toBe(
      `${passwordResetTexts.apiErrorTitle}${errorTexts.rate_limited}`,
    );
    expect(screen.queryByText(passwordResetTexts.requestSentTitle)).toBeNull();
  });

  it("test_request_form_shows_the_api_error_text_when_the_request_fails", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildPasswordResetError(503, "service_unavailable"),
    );
    renderRequestForm();

    // Act
    submitEmail(testEmail);

    // Assert
    await waitForText(errorTexts.service_unavailable);
    expect(screen.queryByText(passwordResetTexts.requestSentTitle)).toBeNull();
  });

  it("test_request_form_renders_the_bengali_texts", () => {
    // Act
    renderRequestForm("bn");

    // Assert
    const bengaliTexts = bengaliMessages.passwordReset;
    expect(screen.queryByText(bengaliTexts.requestText)).not.toBeNull();
    expect(screen.queryByLabelText(bengaliTexts.emailLabel)).not.toBeNull();
    expect(
      screen.queryByRole("button", { name: bengaliTexts.requestSubmit }),
    ).not.toBeNull();
  });
});
