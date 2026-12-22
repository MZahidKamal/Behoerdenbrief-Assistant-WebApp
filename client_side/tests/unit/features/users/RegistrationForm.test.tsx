/**
 * Component tests for the register form (SCREENS S-04, UI_DESIGN §11).
 * The form reads its texts with next-intl and sends with TanStack Query,
 * so each test renders it inside both providers with the real message
 * files. The API client is mocked at the `lib/api/client.ts` level
 * (ARCHITECTURE §9.3); the current time is fixed.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { linkClassName } from "@/components/ui/button";
import { RegistrationForm } from "@/features/users/components/RegistrationForm";
import {
  forgetRegistrationEmail,
  readRegistrationEmail,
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

// The mocked App Router; the tests check where the form goes.
const fakeRouter = vi.hoisted(() => ({ push: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => fakeRouter,
}));

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// Short names for the English texts the tests look for.
const registrationTexts = englishMessages.registration;
const fieldErrorTexts = englishMessages.fieldErrors;

// The visible sentence with the German word, written out: the message value
// holds a rich-text tag, which must never change or show in the text.
const legalAdviceSentences = {
  en: "It is not legal advice (no Rechtsberatung) and does not replace a lawyer or a counselling centre.",
  bn: "এটি আইনি পরামর্শ নয় (Rechtsberatung নয়), এবং এটি আইনজীবী বা পরামর্শ কেন্দ্রের বিকল্প নয়।",
};

// A fixed current time: 15 December 2026 in Berlin.
const fixedCurrentTime = new Date("2026-12-15T10:00:00Z");

/**
 * Render the register form in one UI language.
 *
 * @param locale - The UI language; English by default.
 */
function renderRegistrationForm(locale: SupportedLocale = "en") {
  const queryClient = new QueryClient();
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <RegistrationForm getCurrentTime={() => fixedCurrentTime} />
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
  fireEvent.change(screen.getByLabelText(labelText), {
    target: { value },
  });
}

/** Fill every field with valid invented data and give both consents. */
function fillValidForm() {
  typeIntoField(registrationTexts.emailLabel, "rahim@example.com");
  typeIntoField(registrationTexts.firstNameLabel, "Rahim");
  typeIntoField(registrationTexts.lastNameLabel, "Uddin");
  typeIntoField(registrationTexts.dateOfBirthLabel, "14.05.1990");
  typeIntoField(registrationTexts.passwordLabel, "a-long-passphrase-2026");
  fireEvent.click(
    screen.getByRole("checkbox", {
      name: registrationTexts.disclaimerConsentLabel,
    }),
  );
  fireEvent.click(
    screen.getByRole("checkbox", {
      name: registrationTexts.privacyConsentLabel,
    }),
  );
}

/** Press the submit button. */
function submitForm() {
  fireEvent.click(
    screen.getByRole("button", { name: registrationTexts.submit }),
  );
}

/**
 * Find the error summary after a submit.
 *
 * @returns The alert element that holds the summary title.
 */
async function findErrorSummary(): Promise<HTMLElement> {
  const summaryTitle = await screen.findByText(
    registrationTexts.errorSummaryTitle,
  );
  const summaryElement = summaryTitle.closest<HTMLElement>('[role="alert"]');
  if (summaryElement === null) {
    throw new Error("The error summary has no alert role.");
  }
  return summaryElement;
}

/**
 * Build an ApiError of the registration endpoint.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param fieldErrors - The `errors` list; empty by default.
 * @returns The error.
 */
function buildRegistrationApiError(
  status: number,
  code: string,
  fieldErrors: ApiFieldError[] = [],
): ApiError {
  return new ApiError({
    status,
    code,
    title: "Registration failed",
    detail: null,
    instance: "/api/v1/registrations",
    fieldErrors,
  });
}

/**
 * Find the info alert with the given title after a submit.
 *
 * @param titleText - The visible title of the alert.
 * @returns The alert element.
 */
async function findInfoAlert(titleText: string): Promise<HTMLElement> {
  const alertTitle = await screen.findByText(titleText);
  const alertElement = alertTitle.closest<HTMLElement>('[data-slot="alert"]');
  if (alertElement === null) {
    throw new Error("The title is not inside an alert.");
  }
  return alertElement;
}

/**
 * Give the classes that set a line height or a font weight next to the
 * type token.
 *
 * @param classNames - The classes of an element.
 * @returns The line height and weight classes, in their order.
 */
function getTypeOverrides(classNames: string[]): string[] {
  return classNames.filter((className) => /leading-|\bfont-/.test(className));
}

describe("RegistrationForm", () => {
  it("test_render_registration_form_uses_44px_lg_submit_button", () => {
    // Act
    renderRegistrationForm();

    // Assert: the full-width main button of an auth page is size lg
    // (Design System v2.1 spec.md §3.5).
    const submitButton = document.querySelector("button[type='submit']");
    expect(Array.from(submitButton?.classList ?? [])).toContain("min-h-11");
  });

  beforeEach(() => {
    fakeApiClient.requestApi.mockReset();
    fakeApiClient.requestApi.mockResolvedValue({
      next_step: "enter_verification_code",
    });
    fakeRouter.push.mockReset();
    forgetRegistrationEmail();
  });

  it("test_render_registration_form_shows_all_fields_when_locale_is_en", () => {
    // Act
    renderRegistrationForm();

    // Assert
    expect(
      screen.getByRole("heading", { name: registrationTexts.title }),
    ).toBeDefined();
    for (const labelText of [
      registrationTexts.emailLabel,
      registrationTexts.firstNameLabel,
      registrationTexts.lastNameLabel,
      registrationTexts.dateOfBirthLabel,
      registrationTexts.passwordLabel,
    ]) {
      expect(screen.getByLabelText(labelText).tagName).toBe("INPUT");
    }
    expect(screen.getAllByRole("checkbox")).toHaveLength(2);
    expect(
      screen.getByRole("button", { name: registrationTexts.submit }),
    ).toBeDefined();
  });

  it("test_render_registration_form_shows_bengali_title_when_locale_is_bn", () => {
    // Act
    renderRegistrationForm("bn");

    // Assert
    expect(
      screen.getByRole("heading", { name: bengaliMessages.registration.title }),
    ).toBeDefined();
  });

  it("test_render_registration_form_wraps_last_title_word_in_em", () => {
    // Act
    renderRegistrationForm();

    // Assert: "account" is the accent word; the heading stays one text
    // (DESIGN_HANDOFF §5 "Rules to come").
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.textContent).toBe(registrationTexts.title);
    const accentElements = heading.querySelectorAll("em");
    expect(accentElements).toHaveLength(1);
    expect(accentElements[0].textContent).toBe("account");
    expect(Array.from(accentElements[0].classList)).toContain("accent-word");
  });

  it("test_render_registration_form_in_bengali_puts_last_word_in_em", () => {
    // Act
    renderRegistrationForm("bn");

    // Assert: the last word after the last space (S-04 v2.1 spec.md §2).
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.textContent).toBe(bengaliMessages.registration.title);
    const accentElements = heading.querySelectorAll("em");
    expect(accentElements).toHaveLength(1);
    expect(accentElements[0].textContent).toBe("করুন");
  });

  it("test_render_registration_form_submit_button_has_the_light_sweep", () => {
    // Act
    renderRegistrationForm();

    // Assert: the sweep of S-04 v2.1 design.html `btn-sweep`.
    const submitButton = document.querySelector("button[type='submit']");
    expect(Array.from(submitButton?.classList ?? [])).toContain("btn-sweep");
  });

  it("test_render_registration_form_show_password_button_controls_the_input", () => {
    // Act
    renderRegistrationForm();

    // Assert: the button names its input; its label says the action, so
    // there is no aria-pressed (MEMORY D-312 P3).
    const showPasswordButton = screen.getByRole("button", {
      name: registrationTexts.showPassword,
    });
    expect(showPasswordButton.getAttribute("aria-controls")).toBe(
      screen.getByLabelText(registrationTexts.passwordLabel).id,
    );
    expect(showPasswordButton.hasAttribute("aria-pressed")).toBe(false);
  });

  it("test_render_registration_form_password_button_is_32px_and_44px_on_touch", () => {
    // Act
    renderRegistrationForm();

    // Assert
    const showPasswordButton = screen.getByRole("button", {
      name: registrationTexts.showPassword,
    });
    expect(Array.from(showPasswordButton.classList)).toEqual(
      expect.arrayContaining(["size-8", "pointer-coarse:size-11"]),
    );
  });

  it("test_submit_registration_form_shows_error_summary_when_fields_are_empty", async () => {
    // Arrange
    renderRegistrationForm();

    // Act
    submitForm();

    // Assert
    const errorSummary = await findErrorSummary();
    expect(within(errorSummary).getAllByRole("listitem")).toHaveLength(7);
    expect(
      within(errorSummary).getByRole("link", {
        name: `${registrationTexts.emailLabel}: ${fieldErrorTexts.required}`,
      }).getAttribute("href"),
    ).toBe("#registration-email");
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_submit_registration_form_focuses_summary_when_fields_are_invalid", async () => {
    // Arrange
    renderRegistrationForm();

    // Act
    submitForm();

    // Assert
    const errorSummary = await findErrorSummary();
    await waitFor(() => {
      expect(document.activeElement).toBe(errorSummary);
    });
  });

  it("test_submit_registration_form_focuses_summary_on_first_failed_submit", async () => {
    // Arrange
    renderRegistrationForm();

    // Act: the browser order sends the errors one render after onInvalid.
    await submitInBrowserOrder(
      screen.getByRole<HTMLButtonElement>("button", {
        name: registrationTexts.submit,
      }),
    );

    // Assert: one check without retry, so the render order counts.
    const summaryTitle = screen.queryByText(registrationTexts.errorSummaryTitle);
    expect(summaryTitle).not.toBeNull();
    const errorSummary = (summaryTitle as HTMLElement).closest('[role="alert"]');
    expect(document.activeElement).toBe(errorSummary);
  });

  it("test_type_registration_field_keeps_focus_after_failed_submit", async () => {
    // Arrange: a failed submit moved the focus to the summary.
    renderRegistrationForm();
    submitForm();
    const errorSummary = await findErrorSummary();
    await waitFor(() => {
      expect(document.activeElement).toBe(errorSummary);
    });
    const emailField = screen.getByLabelText(registrationTexts.emailLabel);
    emailField.focus();

    // Act: a valid email removes one error from the summary.
    typeIntoField(registrationTexts.emailLabel, "rahim@example.com");

    // Assert: the focus stays in the field the user types in.
    await waitFor(() => {
      expect(within(errorSummary).getAllByRole("listitem")).toHaveLength(6);
    });
    expect(document.activeElement).toBe(emailField);
  });

  it("test_submit_registration_form_marks_field_invalid_when_its_value_is_wrong", async () => {
    // Arrange
    renderRegistrationForm();
    fillValidForm();
    typeIntoField(registrationTexts.emailLabel, "rahim.example.com");

    // Act
    submitForm();

    // Assert
    const emailInput = screen.getByLabelText(registrationTexts.emailLabel);
    await waitFor(() => {
      expect(emailInput.getAttribute("aria-invalid")).toBe("true");
    });
    expect(emailInput.getAttribute("aria-describedby")).toBe(
      "registration-email-error",
    );
    expect(document.getElementById("registration-email-error")?.textContent).toBe(
      fieldErrorTexts.invalid_format,
    );
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_registration_hint_fields_show_error_then_hint_under_the_input", async () => {
    // Arrange: an age under 18 and a short password, both with a hint.
    renderRegistrationForm();
    fillValidForm();
    typeIntoField(registrationTexts.dateOfBirthLabel, "14.05.2012");
    typeIntoField(registrationTexts.passwordLabel, "short");

    // Act
    submitForm();

    // Assert: label, input, then the error and the hint (Design System
    // v2.1 spec.md §3.4 "Field structure").
    const dateOfBirthInput = screen.getByLabelText(
      registrationTexts.dateOfBirthLabel,
    );
    await waitFor(() => {
      expect(dateOfBirthInput.getAttribute("aria-invalid")).toBe("true");
    });
    expectFieldStructure(dateOfBirthInput, {
      errorId: "registration-date-of-birth-error",
      hintId: "registration-date-of-birth-hint",
    });
    expectFieldStructure(screen.getByLabelText(registrationTexts.passwordLabel), {
      errorId: "registration-password-error",
      hintId: "registration-password-hint",
    });
  });

  it("test_submit_registration_form_marks_consent_invalid_when_unchecked", async () => {
    // Arrange
    renderRegistrationForm();

    // Act
    submitForm();

    // Assert
    const disclaimerCheckbox = screen.getByRole("checkbox", {
      name: registrationTexts.disclaimerConsentLabel,
    });
    await waitFor(() => {
      expect(disclaimerCheckbox.getAttribute("aria-invalid")).toBe("true");
    });
    expect(disclaimerCheckbox.getAttribute("aria-describedby")).toBe(
      "registration-disclaimer-accepted-error",
    );
  });

  it("test_blur_email_field_shows_field_error_when_email_is_invalid", async () => {
    // Arrange
    renderRegistrationForm();
    typeIntoField(registrationTexts.emailLabel, "rahim.example.com");

    // Act
    fireEvent.blur(screen.getByLabelText(registrationTexts.emailLabel));

    // Assert
    expect(await screen.findByText(fieldErrorTexts.invalid_format)).toBeDefined();
    expect(screen.queryByText(registrationTexts.errorSummaryTitle)).toBeNull();
  });

  it("test_submit_registration_form_sends_body_when_all_fields_are_valid", async () => {
    // Arrange
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() => {
      expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
    });
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith(
      "/api/v1/registrations",
      {
        method: "POST",
        body: {
          email: "rahim@example.com",
          password: "a-long-passphrase-2026",
          first_name: "Rahim",
          last_name: "Uddin",
          date_of_birth: "1990-05-14",
          disclaimer_accepted: true,
          privacy_terms_accepted: true,
        },
      },
    );
  });

  it("test_submit_registration_form_disables_button_when_request_is_running", async () => {
    // Arrange: the request never ends.
    fakeApiClient.requestApi.mockReturnValue(new Promise(() => {}));
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    const submitButton = screen.getByRole("button", {
      name: registrationTexts.submit,
    });
    await waitFor(() => {
      expect(submitButton.getAttribute("aria-busy")).toBe("true");
    });
    expect(submitButton.hasAttribute("data-disabled")).toBe(true);
  });

  it("test_submit_registration_form_shows_error_text_when_api_request_fails", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      new ApiError({
        status: 503,
        code: "service_unavailable",
        title: "Service unavailable",
        detail: null,
        instance: null,
        fieldErrors: [],
      }),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    expect(
      await screen.findByText(englishMessages.errors.service_unavailable),
    ).toBeDefined();
    expect(screen.getByText(registrationTexts.apiErrorTitle)).toBeDefined();
  });

  it("test_submit_registration_form_opens_code_page_when_api_returns_201", async () => {
    // Arrange
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert: only the path, so the email is never in the URL.
    await waitFor(() => {
      expect(fakeRouter.push).toHaveBeenCalledWith("/verify-code");
    });
    expect(fakeRouter.push).toHaveBeenCalledTimes(1);
  });

  it("test_submit_registration_form_keeps_email_in_memory_when_api_returns_201", async () => {
    // Arrange
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() => {
      expect(fakeRouter.push).toHaveBeenCalledTimes(1);
    });
    expect(readRegistrationEmail()).toBe("rahim@example.com");
  });

  it("test_submit_registration_form_shows_login_hint_when_account_may_exist", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(409, "possible_existing_account"),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    const infoAlert = await findInfoAlert(
      registrationTexts.possibleExistingAccountTitle,
    );
    expect(
      within(infoAlert).queryByText(
        registrationTexts.possibleExistingAccountText,
      ),
    ).not.toBeNull();
    expect(
      within(infoAlert)
        .getByRole("link", { name: registrationTexts.loginLink })
        .getAttribute("href"),
    ).toBe("/login");
    expect(
      within(infoAlert)
        .getByRole("link", { name: registrationTexts.resetPasswordLink })
        .getAttribute("href"),
    ).toBe("/reset-password");
  });

  it("test_submit_registration_form_hides_email_when_account_may_exist", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(409, "possible_existing_account"),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert: the hint never shows an email (PRD A-07).
    const infoAlert = await findInfoAlert(
      registrationTexts.possibleExistingAccountTitle,
    );
    expect(infoAlert.textContent).not.toContain("rahim@example.com");
  });

  it("test_submit_registration_form_hides_general_alert_when_account_may_exist", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(409, "possible_existing_account"),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    await findInfoAlert(registrationTexts.possibleExistingAccountTitle);
    expect(screen.queryByText(registrationTexts.apiErrorTitle)).toBeNull();
  });

  it("test_submit_registration_form_offers_reactivation_when_account_is_deleted", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(409, "reactivation_available"),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    const infoAlert = await findInfoAlert(
      registrationTexts.reactivationAvailableTitle,
    );
    expect(
      within(infoAlert).queryByText(registrationTexts.reactivationAvailableText),
    ).not.toBeNull();
    expect(
      within(infoAlert)
        .getByRole("link", { name: registrationTexts.reactivateAccountButton })
        .getAttribute("href"),
    ).toBe("/reactivate");
  });

  it.each([
    ["possible_existing_account", registrationTexts.possibleExistingAccountTitle],
    ["reactivation_available", registrationTexts.reactivationAvailableTitle],
  ])(
    "test_submit_registration_form_focuses_info_alert_when_api_returns_%s",
    async (errorCode, alertTitleText) => {
      // Arrange
      fakeApiClient.requestApi.mockRejectedValue(
        buildRegistrationApiError(409, errorCode),
      );
      renderRegistrationForm();
      fillValidForm();

      // Act
      submitForm();

      // Assert
      const infoAlert = await findInfoAlert(alertTitleText);
      await waitFor(() => {
        expect(document.activeElement).toBe(infoAlert);
      });
    },
  );

  it.each([
    ["possible_existing_account", registrationTexts.possibleExistingAccountTitle],
    ["reactivation_available", registrationTexts.reactivationAvailableTitle],
  ])(
    "test_submit_registration_form_gives_status_role_to_alert_of_%s",
    async (errorCode, alertTitleText) => {
      // Arrange
      fakeApiClient.requestApi.mockRejectedValue(
        buildRegistrationApiError(409, errorCode),
      );
      renderRegistrationForm();
      fillValidForm();

      // Act
      submitForm();

      // Assert: a focused info alert is a status (MEMORY D-316 Q1); it
      // takes the focus, but not by Tab.
      const infoAlert = await findInfoAlert(alertTitleText);
      expect(infoAlert.getAttribute("role")).toBe("status");
      expect(infoAlert.getAttribute("tabindex")).toBe("-1");
    },
  );

  it("test_submit_registration_form_shows_field_error_when_server_returns_422", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(422, "validation_failed", [
        {
          pointer: "/date_of_birth",
          code: "minimum_age_not_met",
          detail: "Too young.",
        },
      ]),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert: the field is marked, its text is shown, and there is no
    // general alert.
    const dateField = screen.getByLabelText(registrationTexts.dateOfBirthLabel);
    await waitFor(() => {
      expect(dateField.getAttribute("aria-invalid")).toBe("true");
    });
    expect(
      screen.queryByText(fieldErrorTexts.minimum_age_not_met),
    ).not.toBeNull();
    expect(screen.queryByText(registrationTexts.apiErrorTitle)).toBeNull();
  });

  it("test_submit_registration_form_focuses_summary_when_server_rejects_field", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(422, "validation_failed", [
        { pointer: "/email", code: "invalid_format", detail: "Invalid." },
      ]),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() => {
      expect(document.activeElement?.textContent).toContain(
        registrationTexts.errorSummaryTitle,
      );
    });
  });

  it("test_submit_registration_form_uses_format_text_when_field_code_is_unknown", async () => {
    // Arrange: a field code that has no text in the message files.
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(422, "validation_failed", [
        { pointer: "/first_name", code: "new_server_code", detail: "New." },
      ]),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(fieldErrorTexts.invalid_format)).not.toBeNull();
    });
  });

  it("test_submit_registration_form_shows_too_short_text_when_server_sends_it", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(422, "validation_failed", [
        { pointer: "/last_name", code: "too_short", detail: "Too short." },
      ]),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(fieldErrorTexts.too_short)).not.toBeNull();
    });
  });

  it("test_submit_registration_form_shows_general_alert_when_pointer_is_unknown", async () => {
    // Arrange: a pointer that is not a field of the form.
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(422, "validation_failed", [
        { pointer: "/nickname", code: "invalid_format", detail: "Unknown." },
      ]),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() => {
      expect(
        screen.queryByText(englishMessages.errors.validation_failed),
      ).not.toBeNull();
    });
    expect(screen.queryByText(registrationTexts.apiErrorTitle)).not.toBeNull();
  });

  it("test_submit_registration_form_marks_password_when_password_is_rejected", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(422, "password_rejected"),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    const passwordField = screen.getByLabelText(registrationTexts.passwordLabel);
    await waitFor(() => {
      expect(passwordField.getAttribute("aria-invalid")).toBe("true");
    });
    expect(screen.queryByText(registrationTexts.apiErrorTitle)).toBeNull();
    expect(
      screen.queryByText(fieldErrorTexts.password_rejected),
    ).not.toBeNull();
  });

  it("test_submit_registration_form_stays_on_page_when_api_request_fails", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(503, "service_unavailable"),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() => {
      expect(
        screen.queryByText(englishMessages.errors.service_unavailable),
      ).not.toBeNull();
    });
    expect(fakeRouter.push).not.toHaveBeenCalled();
    expect(readRegistrationEmail()).toBeNull();
  });

  it("test_submit_registration_form_shows_fallback_text_when_error_is_plain", async () => {
    // Arrange: an error that is not an ApiError.
    fakeApiClient.requestApi.mockRejectedValue(new Error("Not an API error."));
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(englishMessages.errors.fallback)).not.toBeNull();
    });
  });

  it("test_toggle_password_visibility_shows_password_when_toggle_is_pressed", () => {
    // Arrange
    renderRegistrationForm();
    const passwordInput = screen.getByLabelText(registrationTexts.passwordLabel);

    // Act
    fireEvent.click(
      screen.getByRole("button", { name: registrationTexts.showPassword }),
    );

    // Assert
    expect(passwordInput.getAttribute("type")).toBe("text");
    expect(
      screen.getByRole("button", { name: registrationTexts.hidePassword }),
    ).toBeDefined();
  });

  it("test_open_disclaimer_shows_full_disclaimer_text_when_toggle_is_pressed", () => {
    // Arrange
    renderRegistrationForm();
    const disclaimerToggle = screen.getByText(registrationTexts.disclaimerToggle);

    // Act
    fireEvent.click(disclaimerToggle);

    // Assert
    const disclaimerDetails = disclaimerToggle.closest("details");
    expect(disclaimerDetails?.open).toBe(true);
    const disclaimerTexts = Array.from(
      disclaimerDetails?.querySelectorAll("p") ?? [],
      (paragraph) => paragraph.textContent,
    );
    expect(disclaimerTexts).toEqual([
      registrationTexts.disclaimerSupportingTool,
      legalAdviceSentences.en,
      registrationTexts.disclaimerCheckInformation,
      registrationTexts.disclaimerUserDecides,
      registrationTexts.disclaimerContactHelp,
    ]);
  });

  it.each(["en", "bn"] as const)(
    "test_disclaimer_marks_rechtsberatung_as_german_when_locale_is_%s",
    (locale) => {
      // Act
      renderRegistrationForm(locale);

      // Assert: only the German word is marked, and the sentence reads as
      // before, character by character (S-04 v2.2 spec.md §2).
      const legalAdviceParagraph = document.querySelectorAll("details p")[1];
      expect(legalAdviceParagraph.textContent).toBe(
        legalAdviceSentences[locale],
      );
      const germanTexts = Array.from(
        document.querySelectorAll("details [lang='de']"),
        (germanElement) => germanElement.textContent,
      );
      expect(germanTexts).toEqual(["Rechtsberatung"]);
    },
  );

  it("test_blur_date_field_uses_system_time_when_no_time_is_given", async () => {
    // Arrange: only Date is faked, at 1 January 2020. A person born on
    // 01.01.2003 is 17 then, but older than 18 on the real date.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2020-01-01T10:00:00Z"));
    try {
      render(
        <NextIntlClientProvider locale="en" messages={englishMessages}>
          <QueryClientProvider client={new QueryClient()}>
            <RegistrationForm />
          </QueryClientProvider>
        </NextIntlClientProvider>,
      );
      typeIntoField(registrationTexts.dateOfBirthLabel, "01.01.2003");

      // Act
      fireEvent.blur(screen.getByLabelText(registrationTexts.dateOfBirthLabel));

      // Assert
      expect(
        await screen.findByText(fieldErrorTexts.minimum_age_not_met),
      ).toBeDefined();
    } finally {
      vi.useRealTimers();
    }
  });

  it("test_submit_button_shows_arrow_icon_after_text_when_idle", () => {
    // Act
    renderRegistrationForm();

    // Assert: the arrow comes last, after the text (S-04 spec.md §3.2).
    const lastButtonElement = screen.getByRole("button", {
      name: registrationTexts.submit,
    }).lastElementChild;
    expect(lastButtonElement?.getAttribute("data-icon")).toBe("inline-end");
    expect(lastButtonElement?.getAttribute("aria-hidden")).toBe("true");
  });

  it("test_busy_submit_button_hides_arrow_and_shows_spinner_last", async () => {
    // Arrange: the request never ends.
    fakeApiClient.requestApi.mockReturnValue(new Promise(() => {}));
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert: only the spinner shows, after the text (MEMORY D-247).
    const submitButton = screen.getByRole("button", {
      name: registrationTexts.submit,
    });
    await waitFor(() => {
      expect(submitButton.getAttribute("aria-busy")).toBe("true");
    });
    expect(submitButton.querySelector("[data-icon='inline-end']")).toBeNull();
    expect(
      submitButton.lastElementChild?.classList.contains("animate-spin"),
    ).toBe(true);
  });

  it("test_privacy_link_shows_external_link_icon_after_its_text", () => {
    // Act
    renderRegistrationForm();

    // Assert: a 13px icon after the text (S-04 v2.1 spec.md §2).
    const lastLinkElement = screen.getByRole("link", {
      name: registrationTexts.privacyTermsLink,
    }).lastElementChild;
    expect(lastLinkElement?.tagName.toLowerCase()).toBe("svg");
    expect(lastLinkElement?.getAttribute("aria-hidden")).toBe("true");
    expect(lastLinkElement?.classList.contains("size-[13px]")).toBe(true);
  });

  it("test_privacy_link_opens_new_tab_with_noopener_noreferrer", () => {
    // Act
    renderRegistrationForm();

    // Assert: the built rel is kept (DESIGN_HANDOFF §7.5).
    const privacyLink = screen.getByRole("link", {
      name: registrationTexts.privacyTermsLink,
    });
    expect(privacyLink.getAttribute("href")).toBe("/legal/datenschutz");
    expect(privacyLink.getAttribute("target")).toBe("_blank");
    expect(privacyLink.getAttribute("rel")).toBe("noopener noreferrer");
  });

  it("test_disclaimer_summary_shows_chevron_before_its_text", () => {
    // Act
    renderRegistrationForm();

    // Assert: the chevron comes first and turns when open (spec.md §3.2).
    const firstSummaryElement = screen.getByText(
      registrationTexts.disclaimerToggle,
    ).firstElementChild;
    expect(firstSummaryElement?.tagName.toLowerCase()).toBe("svg");
    expect(firstSummaryElement?.getAttribute("aria-hidden")).toBe("true");
    expect(
      firstSummaryElement?.classList.contains("group-open:rotate-90"),
    ).toBe(true);
  });

  it("test_open_disclaimer_shows_five_paragraphs_in_tinted_box", () => {
    // Arrange
    renderRegistrationForm();

    // Act
    fireEvent.click(screen.getByText(registrationTexts.disclaimerToggle));

    // Assert: five paragraphs in a box with --foreground at 5 %, in
    // --muted-foreground (S-04 v2.1 design.html `disc-body`).
    const disclaimerBox = screen.getByText(
      registrationTexts.disclaimerSupportingTool,
    ).parentElement;
    expect(Array.from(disclaimerBox?.classList ?? [])).toEqual(
      expect.arrayContaining([
        "bg-[color-mix(in_srgb,var(--foreground)_5%,transparent)]",
        "text-muted-foreground",
      ]),
    );
    expect(disclaimerBox?.querySelectorAll(":scope > p")).toHaveLength(5);
  });

  it("test_consent_labels_use_text_small_at_weight_400", () => {
    // Act
    renderRegistrationForm();

    // Assert: the size and the line come only from the text-small token
    // (13 / 18px, Bengali 13 / 21px), at weight 400, in --foreground
    // (S-04 v2.2 spec.md §2 "Checkbox").
    for (const consentLabelText of [
      registrationTexts.disclaimerConsentLabel,
      registrationTexts.privacyConsentLabel,
    ]) {
      const labelClassNames = screen
        .getByText(consentLabelText)
        .className.split(" ");
      expect(labelClassNames).toEqual(
        expect.arrayContaining(["text-small", "font-normal", "text-foreground"]),
      );
      expect(getTypeOverrides(labelClassNames)).toEqual(["font-normal"]);
    }
  });

  it("test_open_disclaimer_uses_text_small_without_overrides", () => {
    // Act
    renderRegistrationForm();

    // Assert: 13 / 18px at weight 300, Bengali 13 / 21px, all from the
    // text-small token (S-04 v2.2 spec.md §2 "Disclosure").
    const boxClassNames = (
      document.querySelector("details > div")?.className ?? ""
    ).split(" ");
    expect(boxClassNames).toContain("text-small");
    expect(getTypeOverrides(boxClassNames)).toEqual([]);
  });

  it("test_existing_account_links_use_the_shared_link_class", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(409, "possible_existing_account"),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert: the shared link look, a touch target (S-04 v2.1
    // design.html `link-accent tap-target`).
    const infoAlert = await findInfoAlert(
      registrationTexts.possibleExistingAccountTitle,
    );
    const alertLinks = within(infoAlert).getAllByRole("link");
    expect(alertLinks).toHaveLength(2);
    for (const alertLink of alertLinks) {
      expect(alertLink.className.split(" ")).toEqual(
        expect.arrayContaining([
          "tap-target",
          ...linkClassName.split(" "),
        ]),
      );
    }
  });

  it("test_render_registration_form_links_are_touch_targets", () => {
    // Act
    renderRegistrationForm();

    // Assert: at least 44 × 44px on touch screens (DESIGN_HANDOFF §5).
    for (const linkName of [
      registrationTexts.privacyTermsLink,
      registrationTexts.loginLink,
    ]) {
      expect(
        screen.getByRole("link", { name: linkName }).className.split(" "),
      ).toEqual(
        expect.arrayContaining(["tap-target", "pointer-coarse:min-w-11"]),
      );
    }
  });

  it("test_reactivate_link_has_secondary_button_look_at_size_sm", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildRegistrationApiError(409, "reactivation_available"),
    );
    renderRegistrationForm();
    fillValidForm();

    // Act
    submitForm();

    // Assert: a secondary button at size sm (DESIGN_HANDOFF §7.5).
    const infoAlert = await findInfoAlert(
      registrationTexts.reactivationAvailableTitle,
    );
    const reactivateLink = within(infoAlert).getByRole("link", {
      name: registrationTexts.reactivateAccountButton,
    });
    expect(reactivateLink.classList.contains("bg-secondary")).toBe(true);
    expect(reactivateLink.classList.contains("min-h-8")).toBe(true);
  });

  it("test_date_of_birth_input_has_no_inputmode_or_autocomplete", () => {
    // Act
    renderRegistrationForm();

    // Assert: a numeric keypad often has no "." key (DESIGN_HANDOFF §7.5).
    const dateInput = screen.getByLabelText(registrationTexts.dateOfBirthLabel);
    expect(dateInput.hasAttribute("inputmode")).toBe(false);
    expect(dateInput.hasAttribute("autocomplete")).toBe(false);
  });

  it("test_summary_links_of_consents_point_at_their_checkboxes", async () => {
    // Arrange
    renderRegistrationForm();

    // Act
    submitForm();

    // Assert: each link leads to the visible checkbox, which can take the
    // focus, not to its label (MEMORY D-291).
    const errorSummary = await findErrorSummary();
    for (const consentLabelText of [
      registrationTexts.disclaimerConsentLabel,
      registrationTexts.privacyConsentLabel,
    ]) {
      const summaryLink = within(errorSummary).getByRole("link", {
        name: `${consentLabelText}: ${fieldErrorTexts.consent_required}`,
      });
      const targetElement = document.getElementById(
        (summaryLink.getAttribute("href") ?? "").slice(1),
      );
      expect(targetElement?.getAttribute("role")).toBe("checkbox");
      expect(targetElement?.tagName.toLowerCase()).toBe("button");
    }
  });

  it("test_plain_links_use_the_shared_link_class", () => {
    // Act
    renderRegistrationForm();

    // Assert: the shared link look (MEMORY D-291).
    for (const linkName of [
      registrationTexts.privacyTermsLink,
      registrationTexts.loginLink,
    ]) {
      expect(
        screen.getByRole("link", { name: linkName }).className.split(" "),
      ).toEqual(expect.arrayContaining(linkClassName.split(" ")));
    }
  });
});
