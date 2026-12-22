/**
 * Component tests for the personal data card of the profile page
 * (SCREENS S-13, UI_DESIGN §11; MEMORY D-240): the read view, the edit
 * form, the save of only the changed fields, the status texts, the focus
 * and the error handling. The card reads its texts with next-intl and the
 * account with TanStack Query, so each test renders it inside both
 * providers with the real message files. The API client and the login
 * status are fakes, so no network call is made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  createEvent,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PersonalDataCard } from "@/features/profile/components/PersonalDataCard";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import type { SupportedLocale } from "@/i18n/locale-settings";
import { ApiError, type ApiFieldError } from "@/lib/api/client";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { expectFieldStructure } from "@/tests/support/field-structure";
import { buildOwnAccountWithAddress } from "@/tests/support/own-account";
import { submitInBrowserOrder } from "@/tests/support/submit-in-browser-order";

// The mocks are created before vi.mock runs, so the factories can use them.
const fakeApiClient = vi.hoisted(() => ({ requestApi: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: null,
    getAccessToken: async () => "invented-access-token",
  }),
}));

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// Short names for the English texts the tests look for.
const profileTexts = englishMessages.profile;
const registrationTexts = englishMessages.registration;
const completeProfileTexts = englishMessages.completeProfile;
const fieldErrorTexts = englishMessages.fieldErrors;
const errorTexts = englishMessages.errors;

// The saved account, and the answer of a save that changed the city.
const savedAccount = buildOwnAccountWithAddress();
const changedAccount: OwnAccount = {
  ...savedAccount,
  address: {
    address_line: "Musterstraße 1",
    postal_code: "60311",
    city: "Offenbach am Main",
  },
};

// A fixed time in Berlin's day 2026-12-17, for the age check.
const fixedCurrentTime = new Date("2026-12-17T12:00:00Z");

// The status text stays 5 seconds after the form closed (MEMORY D-240).
const statusDisplayMilliseconds = 5000;

/** The options the card passes to the mocked `requestApi`. */
type RequestOptions = { method: string; accessToken?: string; body?: unknown };

/**
 * Let the mocked API answer `PATCH /me` with the given result; `GET /me`
 * gives the saved account.
 *
 * @param patchResult - Gives the result of each `PATCH /me` call.
 */
function answerApiCalls(patchResult: () => Promise<OwnAccount>) {
  fakeApiClient.requestApi.mockImplementation(
    async (_path: string, requestOptions: RequestOptions) =>
      requestOptions.method === "PATCH" ? patchResult() : savedAccount,
  );
}

/**
 * Give the body of every `PATCH /me` call so far.
 *
 * @returns One body per call.
 */
function getPatchBodies(): unknown[] {
  return (fakeApiClient.requestApi.mock.calls as Array<[string, RequestOptions]>)
    .filter(([, requestOptions]) => requestOptions.method === "PATCH")
    .map(([, requestOptions]) => requestOptions.body);
}

/**
 * Render the card in one UI language, with the saved account already in
 * the cache, as under UserRouteGuard.
 *
 * @param locale - The UI language; English by default.
 * @param getCurrentTime - Gives the time for the age check.
 * @returns The query client, so a test can read the cache.
 */
function renderPersonalDataCard(
  locale: SupportedLocale = "en",
  getCurrentTime: () => Date = () => fixedCurrentTime,
) {
  // No retries, so a failed request shows its error at once.
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  queryClient.setQueryData(ownAccountQueryKey, savedAccount);
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <PersonalDataCard getCurrentTime={getCurrentTime} />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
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

/** Open the edit form with the Edit button. */
function openForm() {
  fireEvent.click(getButton(profileTexts.editButton));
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

/**
 * Type a value into the text field with the given label.
 *
 * @param labelText - The visible label of the field.
 * @param value - The text to type.
 */
function typeIntoField(labelText: string, value: string) {
  fireEvent.change(getInput(labelText), { target: { value } });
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
 * Build an ApiError of `PATCH /api/v1/me`.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param fieldErrors - The `errors` list; empty by default.
 * @returns The error.
 */
function buildOwnAccountApiError(
  status: number,
  code: string,
  fieldErrors: ApiFieldError[] = [],
): ApiError {
  return new ApiError({
    status,
    code,
    title: "Request failed",
    detail: null,
    instance: "/api/v1/me",
    fieldErrors,
  });
}

/**
 * Wait until the save has ended with an error, and let React render.
 *
 * @param queryClient - The query client of the rendered card.
 */
async function waitForFailedSave(queryClient: QueryClient) {
  await waitFor(() => {
    expect(queryClient.getMutationCache().getAll()[0]?.state.status).toBe(
      "error",
    );
  });
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  answerApiCalls(async () => changedAccount);
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

/** Let waiting promises and zero-delay timers run under fake timers. */
async function runPendingWork() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

/** Save the open form without a change, under fake timers. */
async function saveWithoutChange() {
  fireEvent.click(getButton(profileTexts.saveButton));
  await runPendingWork();
}

describe("PersonalDataCard", () => {
  it("test_personal_data_card_shows_name_date_and_address_in_read_view", () => {
    // Act
    renderPersonalDataCard();

    // Assert
    const heading = screen.queryByRole("heading", { level: 2 });
    expect((heading as HTMLElement).textContent).toBe(
      profileTexts.personalDataTitle,
    );
    expect(screen.queryByText(profileTexts.personalDataText)).not.toBeNull();
    expect(
      Array.from(document.querySelectorAll("dl > div"), (entry) => [
        entry.querySelector("dt")?.textContent,
        entry.querySelector("dd")?.textContent,
      ]),
    ).toEqual([
      [registrationTexts.firstNameLabel, "Rahim"],
      [registrationTexts.lastNameLabel, "Uddin"],
      [registrationTexts.dateOfBirthLabel, "14.05.1990"],
      [profileTexts.addressLabel, "Musterstraße 1, 60311 Frankfurt am Main"],
    ]);
    const address = screen.queryByText("Musterstraße 1, 60311 Frankfurt am Main");
    expect((address as HTMLElement).getAttribute("lang")).toBe("de");
    expect(screen.queryByLabelText(registrationTexts.firstNameLabel)).toBeNull();
    expect(getStatusText()).toBe("");
  });

  it("test_personal_data_card_opens_filled_form_with_focus_on_first_name", () => {
    // Arrange
    renderPersonalDataCard();

    // Act
    openForm();

    // Assert
    const firstNameInput = getInput(registrationTexts.firstNameLabel);
    expect(firstNameInput.value).toBe("Rahim");
    expect(getInput(registrationTexts.lastNameLabel).value).toBe("Uddin");
    expect(getInput(registrationTexts.dateOfBirthLabel).value).toBe("14.05.1990");
    expect(getInput(completeProfileTexts.addressLineLabel).value).toBe(
      "Musterstraße 1",
    );
    expect(getInput(completeProfileTexts.postalCodeLabel).value).toBe("60311");
    expect(getInput(completeProfileTexts.cityLabel).value).toBe(
      "Frankfurt am Main",
    );
    expect(document.activeElement).toBe(firstNameInput);
    expect(screen.queryByRole("button", { name: profileTexts.editButton })).toBeNull();
  });

  it("test_personal_data_card_cancel_closes_form_and_focuses_edit_button", () => {
    // Arrange
    renderPersonalDataCard();
    openForm();

    // Act
    fireEvent.click(getButton(profileTexts.cancelButton));

    // Assert
    expect(screen.queryByLabelText(registrationTexts.firstNameLabel)).toBeNull();
    expect(document.activeElement).toBe(getButton(profileTexts.editButton));
    expect(getStatusText()).toBe("");
    expect(getPatchBodies()).toHaveLength(0);
  });

  it("test_personal_data_card_cancel_drops_typed_values_for_next_edit", () => {
    // Arrange
    renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.firstNameLabel, "Karim");
    fireEvent.click(getButton(profileTexts.cancelButton));

    // Act
    openForm();

    // Assert
    expect(getInput(registrationTexts.firstNameLabel).value).toBe("Rahim");
  });

  it("test_personal_data_card_sends_only_the_changed_first_name", async () => {
    // Arrange
    renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.firstNameLabel, " Rahima ");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert
    await waitFor(() => {
      expect(getPatchBodies()).toHaveLength(1);
    });
    expect(getPatchBodies()[0]).toStrictEqual({ first_name: "Rahima" });
  });

  it("test_personal_data_card_sends_all_address_fields_when_city_changed", async () => {
    // Arrange
    renderPersonalDataCard();
    openForm();
    typeIntoField(completeProfileTexts.cityLabel, "Offenbach am Main");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert
    await waitFor(() => {
      expect(getPatchBodies()).toHaveLength(1);
    });
    expect(getPatchBodies()[0]).toStrictEqual({
      address_line: "Musterstraße 1",
      postal_code: "60311",
      city: "Offenbach am Main",
    });
  });

  it("test_personal_data_card_sends_no_request_when_nothing_changed", async () => {
    // Arrange
    renderPersonalDataCard();
    openForm();

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.noChangesText);
    });
    expect(screen.queryByLabelText(registrationTexts.firstNameLabel)).toBeNull();
    // The focus moves in an effect after the render that shows the status
    // text, so it gets its own wait (MEMORY K-80).
    await waitFor(() => {
      expect(document.activeElement).toBe(getButton(profileTexts.editButton));
    });
    expect(getPatchBodies()).toHaveLength(0);
  });

  it("test_personal_data_card_shows_saved_status_and_new_values_after_save", async () => {
    // Arrange
    renderPersonalDataCard();
    openForm();
    typeIntoField(completeProfileTexts.cityLabel, "Offenbach am Main");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.savedText);
    });
    expect(
      screen.queryByText("Musterstraße 1, 60311 Offenbach am Main"),
    ).not.toBeNull();
    // The focus moves in an effect after the render that shows the status
    // text, so it gets its own wait (MEMORY K-80).
    await waitFor(() => {
      expect(document.activeElement).toBe(getButton(profileTexts.editButton));
    });
  });

  it("test_personal_data_card_drops_the_old_edit_after_a_save", async () => {
    // Arrange: the server answers with another spelling than the typed one.
    renderPersonalDataCard();
    openForm();
    typeIntoField(completeProfileTexts.cityLabel, "  Offenbach am Main");
    fireEvent.click(getButton(profileTexts.saveButton));
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.savedText);
    });

    // Act
    openForm();

    // Assert: the form starts from the cache, not from the old typing.
    expect(getInput(completeProfileTexts.cityLabel).value).toBe(
      "Offenbach am Main",
    );
    expect(getStatusText()).toBe("");
  });

  it("test_personal_data_card_shows_client_errors_in_summary_with_focus", async () => {
    // Arrange
    renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.lastNameLabel, "");
    typeIntoField(completeProfileTexts.postalCodeLabel, "603111");

    // Act: the browser order sends the errors one render after onInvalid.
    await submitInBrowserOrder(getButton(profileTexts.saveButton));

    // Assert: one check without retry, so the render order counts.
    const summaryTitle = screen.queryByText(completeProfileTexts.errorSummaryTitle);
    expect(summaryTitle).not.toBeNull();
    const errorSummary = (summaryTitle as HTMLElement).closest('[role="alert"]');
    expect(document.activeElement).toBe(errorSummary);
    expect((errorSummary as HTMLElement).querySelectorAll("li")).toHaveLength(2);
    expect(
      document.getElementById("personal-data-postal-code-error")?.textContent,
    ).toBe(fieldErrorTexts.invalid_format);
    expect(getPatchBodies()).toHaveLength(0);
  });

  it("test_personal_data_card_shows_error_then_hint_under_the_input", async () => {
    // Arrange
    renderPersonalDataCard();
    openForm();
    typeIntoField(completeProfileTexts.postalCodeLabel, "603111");

    // Act
    await submitInBrowserOrder(getButton(profileTexts.saveButton));

    // Assert: the error, then the hint, under each input, and the inputs
    // are described in that order (Design System v2.1 spec.md §3.4).
    expectFieldStructure(getInput(completeProfileTexts.postalCodeLabel), {
      errorId: "personal-data-postal-code-error",
      hintId: "personal-data-postal-code-hint",
    });
    expectFieldStructure(getInput(registrationTexts.dateOfBirthLabel), {
      hintId: "personal-data-date-of-birth-hint",
    });
  });

  it("test_personal_data_card_shows_server_field_errors_at_the_fields", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildOwnAccountApiError(422, "validation_failed", [
        {
          pointer: "/date_of_birth",
          code: "minimum_age_not_met",
          detail: "Invented.",
        },
      ]);
    });
    renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.dateOfBirthLabel, "15.05.1990");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert: the error is at the field, and the summary takes the focus.
    await waitFor(() => {
      expect(
        document.getElementById("personal-data-date-of-birth-error")
          ?.textContent,
      ).toBe(fieldErrorTexts.minimum_age_not_met);
    });
    const summaryTitle = screen.queryByText(completeProfileTexts.errorSummaryTitle);
    const errorSummary = (summaryTitle as HTMLElement).closest('[role="alert"]');
    await waitFor(() => {
      expect(document.activeElement).toBe(errorSummary);
    });
    expect(screen.queryByText(profileTexts.apiErrorTitle)).toBeNull();
  });

  it("test_personal_data_card_shows_profile_text_for_possible_existing_account", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildOwnAccountApiError(409, "possible_existing_account");
    });
    renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.firstNameLabel, "Karim");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert: the text for logged-out users is not shown.
    expect(
      await screen.findByText(profileTexts.possibleExistingAccountText),
    ).not.toBeNull();
    expect(screen.queryByText(profileTexts.apiErrorTitle)).not.toBeNull();
    expect(screen.queryByText(errorTexts.possible_existing_account)).toBeNull();
  });

  it("test_personal_data_card_shows_api_error_text_for_other_errors", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildOwnAccountApiError(0, "network_error");
    });
    renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.firstNameLabel, "Karim");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert
    expect(await screen.findByText(errorTexts.network_error)).not.toBeNull();
    expect(screen.queryByText(profileTexts.apiErrorTitle)).not.toBeNull();
    expect(screen.queryByText(profileTexts.possibleExistingAccountText)).toBeNull();
  });

  it.each([
    [401, "session_expired"],
    [403, "account_deleted"],
  ])("test_personal_data_card_shows_no_alert_for_%s", async (status, code) => {
    // Arrange
    answerApiCalls(async () => {
      throw buildOwnAccountApiError(status, code);
    });
    const queryClient = renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.firstNameLabel, "Karim");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));
    await waitForFailedSave(queryClient);

    // Assert: ExpiredSessionHandler ends the session; no alert here.
    expect(screen.queryByText(profileTexts.apiErrorTitle)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("test_personal_data_card_blocks_save_and_cancel_while_saving", async () => {
    // Arrange: the save never answers.
    answerApiCalls(() => new Promise<OwnAccount>(() => {}));
    renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.firstNameLabel, "Karim");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert
    await waitFor(() => {
      expect(getButton(profileTexts.saveButton).getAttribute("aria-busy")).toBe(
        "true",
      );
    });
    expect(getButton(profileTexts.saveButton).hasAttribute("data-disabled")).toBe(
      true,
    );
    expect(
      getButton(profileTexts.cancelButton).hasAttribute("data-disabled"),
    ).toBe(true);
  });

  it("test_personal_data_card_keeps_typed_values_when_save_fails", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildOwnAccountApiError(0, "network_error");
    });
    renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.firstNameLabel, "Karim");
    typeIntoField(completeProfileTexts.cityLabel, "Offenbach am Main");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert
    expect(await screen.findByText(errorTexts.network_error)).not.toBeNull();
    expect(getInput(registrationTexts.firstNameLabel).value).toBe("Karim");
    expect(getInput(completeProfileTexts.cityLabel).value).toBe(
      "Offenbach am Main",
    );
    expect(getStatusText()).toBe("");
  });

  it("test_personal_data_card_marks_german_inputs_with_lang_de", () => {
    // Arrange
    renderPersonalDataCard();

    // Act
    openForm();

    // Assert: only the address is German text (UI_DESIGN §12).
    for (const labelText of [
      completeProfileTexts.addressLineLabel,
      completeProfileTexts.postalCodeLabel,
      completeProfileTexts.cityLabel,
    ]) {
      expect(getInput(labelText).getAttribute("lang")).toBe("de");
    }
    expect(
      getInput(registrationTexts.firstNameLabel).getAttribute("lang"),
    ).toBeNull();
  });

  it("test_personal_data_card_shows_bengali_texts_when_locale_is_bn", () => {
    // Arrange
    const bengaliProfileTexts = bengaliMessages.profile;
    renderPersonalDataCard("bn");

    // Act
    fireEvent.click(getButton(bengaliProfileTexts.editButton));

    // Assert
    const heading = screen.queryByRole("heading", { level: 2 });
    expect((heading as HTMLElement).textContent).toBe(
      bengaliProfileTexts.personalDataTitle,
    );
    expect(
      screen.queryByLabelText(bengaliMessages.registration.firstNameLabel),
    ).not.toBeNull();
    expect(
      screen.queryByRole("button", { name: bengaliProfileTexts.saveButton }),
    ).not.toBeNull();
  });

  it("test_personal_data_card_marks_german_label_words_in_bengali", () => {
    // Arrange
    renderPersonalDataCard("bn");

    // Act
    fireEvent.click(getButton(bengaliMessages.profile.editButton));

    // Assert: the whole label is the accessible name, and only the German
    // words are marked.
    for (const [labelText, germanWords] of [
      ["রাস্তা ও বাড়ির নম্বর (Straße und Hausnummer)", "Straße und Hausnummer"],
      ["পোস্ট কোড (Postleitzahl)", "Postleitzahl"],
      ["শহর (Ort)", "Ort"],
    ]) {
      const fieldInput = screen.queryByRole("textbox", { name: labelText });
      expect(fieldInput).not.toBeNull();
      expect(
        document.querySelector(`label[for="${fieldInput?.id}"] [lang="de"]`)
          ?.textContent,
      ).toBe(germanWords);
      // Label is a flex row with a gap: a second child would put a space
      // around the German words.
      expect(
        document.querySelector(`label[for="${fieldInput?.id}"]`)?.childNodes,
      ).toHaveLength(1);
    }
  });

  it("test_personal_data_card_marks_german_words_in_error_summary", async () => {
    // Arrange: a field with German words and one without them are empty.
    renderPersonalDataCard("bn");
    fireEvent.click(getButton(bengaliMessages.profile.editButton));
    for (const fieldId of ["personal-data-first-name", "personal-data-city"]) {
      fireEvent.change(document.getElementById(fieldId) as HTMLElement, {
        target: { value: "" },
      });
    }

    // Act
    fireEvent.click(getButton(bengaliMessages.profile.saveButton));

    // Assert
    await waitFor(() => {
      expect(screen.queryAllByRole("link")).toHaveLength(2);
    });
    const requiredText = bengaliMessages.fieldErrors.required;
    expect(
      screen
        .getAllByRole("link")
        .map((link) => [
          link.textContent,
          link.querySelector('[lang="de"]')?.textContent,
        ]),
    ).toEqual([
      [
        `${bengaliMessages.registration.firstNameLabel}: ${requiredText}`,
        undefined,
      ],
      [`শহর (Ort): ${requiredText}`, "Ort"],
    ]);
  });

  it("test_personal_data_card_checks_age_with_today_in_berlin", async () => {
    // Arrange: on 17.12.2026 a person born on 18.12.2008 is 17; the page
    // stays open until the next day.
    let currentTime = fixedCurrentTime;
    renderPersonalDataCard("en", () => currentTime);
    openForm();
    typeIntoField(registrationTexts.dateOfBirthLabel, "18.12.2008");
    currentTime = new Date("2026-12-18T12:00:00Z");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert: the check uses the day of the save, so the person is 18.
    await waitFor(() => {
      expect(getPatchBodies()).toHaveLength(1);
    });
    expect(getPatchBodies()[0]).toStrictEqual({ date_of_birth: "2008-12-18" });
  });

  it("test_personal_data_card_shows_nothing_while_account_is_unknown", () => {
    // Arrange: no account in the cache, and `GET /me` never answers.
    fakeApiClient.requestApi.mockImplementation(
      () => new Promise<OwnAccount>(() => {}),
    );
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    // Act
    const { container } = render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={queryClient}>
          <PersonalDataCard />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert
    expect(container.innerHTML).toBe("");
  });

  it("test_personal_data_card_shows_format_text_for_unknown_code", async () => {
    // Arrange: a field error code without its own text.
    answerApiCalls(async () => {
      throw buildOwnAccountApiError(422, "validation_failed", [
        { pointer: "/last_name", code: "invented_code", detail: "Invented." },
      ]);
    });
    renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.lastNameLabel, "Uddin-Khan");

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert
    await waitFor(() => {
      expect(
        document.getElementById("personal-data-last-name-error")?.textContent,
      ).toBe(fieldErrorTexts.invalid_format);
    });
  });

  it("test_personal_data_card_shows_status_after_edit_button", async () => {
    // Arrange
    renderPersonalDataCard();
    openForm();

    // Act
    fireEvent.click(getButton(profileTexts.saveButton));

    // Assert: the status follows the Edit button in reading order.
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.noChangesText);
    });
    const editButton = getButton(profileTexts.editButton);
    expect(editButton.compareDocumentPosition(screen.getByRole("status"))).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("test_personal_data_card_clears_status_after_five_seconds", async () => {
    // Arrange
    vi.useFakeTimers();
    renderPersonalDataCard();
    openForm();
    await saveWithoutChange();
    expect(getStatusText()).toBe(profileTexts.noChangesText);

    // Act
    act(() => {
      vi.advanceTimersByTime(statusDisplayMilliseconds - 1);
    });
    const statusTextJustBeforeEnd = getStatusText();
    act(() => {
      vi.advanceTimersByTime(1);
    });

    // Assert
    expect(statusTextJustBeforeEnd).toBe(profileTexts.noChangesText);
    expect(getStatusText()).toBe("");
  });

  it("test_personal_data_card_clears_status_when_edit_opens_again", async () => {
    // Arrange
    renderPersonalDataCard();
    openForm();
    fireEvent.click(getButton(profileTexts.saveButton));
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.noChangesText);
    });

    // Act: well within the five seconds.
    openForm();

    // Assert
    expect(getStatusText()).toBe("");
  });

  it("test_personal_data_card_clears_status_timer_on_unmount", async () => {
    // Arrange
    vi.useFakeTimers();
    const setTimeoutSpy = vi.spyOn(globalThis, "setTimeout");
    const clearTimeoutSpy = vi.spyOn(globalThis, "clearTimeout");
    const consoleErrorSpy = vi.spyOn(console, "error");
    renderPersonalDataCard();
    openForm();
    await saveWithoutChange();
    const statusTimerIndex = setTimeoutSpy.mock.calls.findIndex(
      (setTimeoutArguments) => setTimeoutArguments[1] === statusDisplayMilliseconds,
    );
    const statusTimerId = setTimeoutSpy.mock.results[statusTimerIndex]?.value;

    // Act
    cleanup();
    act(() => {
      vi.advanceTimersByTime(statusDisplayMilliseconds);
    });

    // Assert
    expect(statusTimerId).toBeDefined();
    expect(clearTimeoutSpy).toHaveBeenCalledWith(statusTimerId);
    expect(consoleErrorSpy).not.toHaveBeenCalled();
  });

  it("test_personal_data_card_hides_edit_button_while_form_is_open", () => {
    // Arrange
    renderPersonalDataCard();
    const editButton = getButton(profileTexts.editButton);

    // Act
    openForm();

    // Assert: the same button stays in the page, hidden for everyone.
    expect(document.contains(editButton)).toBe(true);
    expect(editButton.closest("[hidden]")).not.toBeNull();
    fireEvent.click(getButton(profileTexts.cancelButton));
    expect(editButton.closest("[hidden]")).toBeNull();
    expect(document.activeElement).toBe(editButton);
  });

  it("test_personal_data_card_keeps_one_status_region_while_editing", async () => {
    // Arrange
    renderPersonalDataCard();
    const statusRegion = screen.getByRole("status");

    // Act
    openForm();

    // Assert: only its content changes, so a screen reader announces it.
    expect(screen.queryByRole("status")).toBe(statusRegion);
    fireEvent.click(getButton(profileTexts.saveButton));
    await waitFor(() => {
      expect(getStatusText()).toBe(profileTexts.noChangesText);
    });
    expect(screen.queryByRole("status")).toBe(statusRegion);
    expect(statusRegion.querySelector("svg")?.getAttribute("aria-hidden")).toBe(
      "true",
    );
  });

  it("test_personal_data_card_postal_code_takes_five_characters", () => {
    // Arrange
    renderPersonalDataCard();

    // Act
    openForm();

    // Assert
    expect(getInput(completeProfileTexts.postalCodeLabel).maxLength).toBe(5);
    expect(getInput(completeProfileTexts.cityLabel).maxLength).toBe(-1);
  });

  it.each([
    ["save", profileTexts.saveButton],
    ["cancel", profileTexts.cancelButton],
  ])(
    "test_personal_data_card_%s_mouse_down_keeps_field_focus",
    (_buttonKind, buttonName) => {
      // Arrange
      renderPersonalDataCard();
      openForm();
      const button = getButton(buttonName);
      const mouseDownEvent = createEvent.mouseDown(button);

      // Act
      fireEvent(button, mouseDownEvent);

      // Assert: the browser does not move the focus to the button.
      expect(mouseDownEvent.defaultPrevented).toBe(true);
    },
  );

  it("test_personal_data_card_mouse_save_after_blur_error_shows_summary", async () => {
    // Arrange: the empty field shows its error when it loses the focus.
    renderPersonalDataCard();
    openForm();
    typeIntoField(registrationTexts.firstNameLabel, "");
    fireEvent.blur(getInput(registrationTexts.firstNameLabel));
    await waitFor(() => {
      expect(
        document.getElementById("personal-data-first-name-error")?.textContent,
      ).toBe(fieldErrorTexts.required);
    });
    const saveButton = getButton(profileTexts.saveButton);

    // Act: a mouse click is mousedown, then the click.
    fireEvent.mouseDown(saveButton);
    await submitInBrowserOrder(saveButton);

    // Assert: one check without retry, so the render order counts.
    const summaryTitle = screen.queryByText(completeProfileTexts.errorSummaryTitle);
    expect(summaryTitle).not.toBeNull();
    const errorSummary = (summaryTitle as HTMLElement).closest('[role="alert"]');
    expect(document.activeElement).toBe(errorSummary);
    expect((errorSummary as HTMLElement).querySelectorAll("li")).toHaveLength(1);
    expect(getPatchBodies()).toHaveLength(0);
  });
});
