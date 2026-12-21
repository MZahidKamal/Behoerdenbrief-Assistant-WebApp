/**
 * Component tests for the authority form of the admin authorities page
 * (SCREENS S-17; API_DESIGN §1.12, §5.2): the fields, the checks, the save
 * of a new authority and of only the changed fields, the rows of other
 * names, the server errors, the focus and the saving state. The form reads
 * its texts with next-intl and saves with TanStack Query, so each test
 * renders it inside both providers with the real message files. The API
 * client and the login status are fakes, so no network call is made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthorityForm } from "@/features/admin/components/AuthorityForm";
import type { AdminAuthority } from "@/features/admin/authority-types";
import type { SupportedLocale } from "@/i18n/locale-settings";
import { ApiError, type ApiFieldError } from "@/lib/api/client";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildAdminAuthority } from "@/tests/support/admin-authority";
import { buildApiError } from "@/tests/support/api-error";
import { expectFieldStructure } from "@/tests/support/field-structure";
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
const texts = englishMessages.adminAuthorities;
const fieldErrorTexts = englishMessages.fieldErrors;
const errorTexts = englishMessages.errors;

const savedAuthority = buildAdminAuthority();

/** The options the form passes to the mocked `requestApi`. */
type RequestOptions = { method: string; body?: unknown };

/**
 * Let the mocked API answer each method with the given result.
 *
 * @param results - Gives the result of each `POST` and each `PATCH`.
 */
function answerApiCalls(results: {
  post?: () => Promise<AdminAuthority>;
  patch?: () => Promise<AdminAuthority>;
}) {
  fakeApiClient.requestApi.mockImplementation(
    async (_path: string, requestOptions: RequestOptions) => {
      if (requestOptions.method === "POST") {
        return (results.post ?? (async () => savedAuthority))();
      }
      return (results.patch ?? (async () => savedAuthority))();
    },
  );
}

/**
 * Give the body of every request of one method so far.
 *
 * @param method - `POST` or `PATCH`.
 * @returns One body per call.
 */
function getBodies(method: string): unknown[] {
  return (fakeApiClient.requestApi.mock.calls as Array<[string, RequestOptions]>)
    .filter(([, requestOptions]) => requestOptions.method === method)
    .map(([, requestOptions]) => requestOptions.body);
}

/**
 * Render the form in one UI language.
 *
 * @param authority - The authority to edit, or null for a new one.
 * @param locale - The UI language; English by default.
 * @returns The fake for `onClosed`.
 */
function renderAuthorityForm(
  authority: AdminAuthority | null,
  locale: SupportedLocale = "en",
) {
  const onClosed = vi.fn();
  // No retries, so a failed request shows its error at once.
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <AuthorityForm authority={authority} onClosed={onClosed} />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return onClosed;
}

/** Give a button by its visible name. */
function getButton(buttonName: string): HTMLButtonElement {
  return screen.getByRole<HTMLButtonElement>("button", { name: buttonName });
}

/** Give the input with the given label. */
function getInput(labelText: string): HTMLInputElement {
  return screen.getByLabelText<HTMLInputElement>(labelText);
}

/** Type a value into the field with the given label. */
function typeIntoField(labelText: string, value: string) {
  fireEvent.change(getInput(labelText), { target: { value } });
}

/** Add a row of other names and type its name. */
function addAlternativeName(rowNumber: number, value: string) {
  fireEvent.click(getButton(texts.addAlternativeNameButton));
  typeIntoField(`Other name ${rowNumber}`, value);
}

/** Press Save. */
function pressSave() {
  fireEvent.click(getButton(texts.saveButton));
}

/** Give the checkbox "Active". */
function getActiveCheckbox(): HTMLElement {
  return screen.getByRole("checkbox", { name: texts.activeLabel });
}

/** Give the error summary with its title, or null. */
function queryErrorSummary(): HTMLElement | null {
  return screen
    .queryAllByRole("alert")
    .find((alert) => alert.textContent?.includes(texts.errorSummaryTitle)) ?? null;
}

/** Give the text of the error under a field, or null. */
function getErrorTextById(errorId: string): string | null {
  return document.getElementById(errorId)?.textContent ?? null;
}

/**
 * Build a `422 validation_failed` with the given field errors.
 *
 * @param fieldErrors - The `errors` list of the answer.
 * @returns The error.
 */
function buildValidationError(fieldErrors: ApiFieldError[]): ApiError {
  return new ApiError({
    status: 422,
    code: "validation_failed",
    title: "Request failed",
    detail: null,
    instance: "/api/v1/admin/authorities",
    fieldErrors,
  });
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  answerApiCalls({});
});

describe("AuthorityForm: opening", () => {
  it("test_active_label_stays_in_foreground_colour", () => {
    // Act
    renderAuthorityForm(null);

    // Assert: a checkbox label keeps --foreground (design.html), not the
    // muted colour of a field label.
    const labelClassNames = Array.from(
      screen.getByText(texts.activeLabel).classList,
    );
    expect(labelClassNames).toContain("text-foreground");
  });

  it("test_form_for_a_new_authority_opens_empty_with_focus_on_name", () => {
    // Act
    renderAuthorityForm(null);

    // Assert
    const heading = screen.getByRole("heading", { level: 2 });
    expect(heading.textContent).toBe(texts.createTitle);
    const nameInput = getInput(texts.displayNameLabel);
    expect(nameInput.value).toBe("");
    expect(nameInput.getAttribute("lang")).toBe("de");
    expect(document.activeElement).toBe(nameInput);
    expect(getInput(texts.descriptionLabel).value).toBe("");
    expect(getActiveCheckbox().getAttribute("aria-checked")).toBe("false");
    expect(screen.queryByLabelText(/^Other name \d+$/)).toBeNull();
  });

  it("test_form_for_an_edit_opens_filled_with_the_saved_values", () => {
    // Act
    renderAuthorityForm(
      buildAdminAuthority({ alternative_names: ["Die Techniker", "TK"] }),
    );

    // Assert
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe(
      texts.editTitle,
    );
    expect(getInput(texts.displayNameLabel).value).toBe(
      "Techniker Krankenkasse (TK)",
    );
    expect(getInput(texts.descriptionLabel).value).toBe("Gesetzliche Krankenkasse");
    expect(getInput("Other name 1").value).toBe("Die Techniker");
    expect(getInput("Other name 2").value).toBe("TK");
    expect(getActiveCheckbox().getAttribute("aria-checked")).toBe("true");
  });

  it("test_form_shows_bengali_labels", () => {
    // Act
    renderAuthorityForm(null, "bn");

    // Assert
    expect(getInput(bengaliMessages.adminAuthorities.displayNameLabel)).not.toBeNull();
    expect(
      screen.getByRole("button", {
        name: bengaliMessages.adminAuthorities.saveButton,
      }),
    ).not.toBeNull();
  });
});

describe("AuthorityForm: adding an authority", () => {
  it("test_form_sends_post_with_all_four_fields_for_a_new_authority", async () => {
    // Arrange
    const onClosed = renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "  Jobcenter Frankfurt  ");
    typeIntoField(texts.descriptionLabel, "Arbeitsagentur");
    addAlternativeName(1, " JC ");
    fireEvent.click(getActiveCheckbox());

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(onClosed).toHaveBeenCalledWith("created", savedAuthority);
    });
    expect(getBodies("POST")).toEqual([
      {
        display_name: "Jobcenter Frankfurt",
        description: "Arbeitsagentur",
        alternative_names: ["JC"],
        is_active: true,
      },
    ]);
  });

  it("test_form_sends_null_description_when_it_is_empty", async () => {
    // Arrange
    const onClosed = renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "Jobcenter");

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(onClosed).toHaveBeenCalledWith("created", savedAuthority);
    });
    expect(getBodies("POST")).toEqual([
      {
        display_name: "Jobcenter",
        description: null,
        alternative_names: [],
        is_active: false,
      },
    ]);
  });

  it("test_form_shows_saving_state_while_the_request_runs", async () => {
    // Arrange
    answerApiCalls({ post: () => new Promise(() => {}) });
    renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "Jobcenter");

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(getButton(texts.saveButton).getAttribute("aria-busy")).toBe("true");
    });
    expect(getButton(texts.cancelButton).disabled).toBe(true);
    expect(getButton(texts.addAlternativeNameButton).disabled).toBe(true);
  });
});

describe("AuthorityForm: editing an authority", () => {
  it("test_form_closes_without_request_when_nothing_changed", () => {
    // Arrange
    const onClosed = renderAuthorityForm(savedAuthority);

    // Act
    pressSave();

    // Assert
    return waitFor(() => {
      expect(onClosed).toHaveBeenCalledWith("unchanged", savedAuthority);
      expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
    });
  });

  it("test_form_sends_patch_with_only_the_changed_fields", async () => {
    // Arrange
    const changedAuthority = buildAdminAuthority({ display_name: "TK" });
    answerApiCalls({ patch: async () => changedAuthority });
    const onClosed = renderAuthorityForm(savedAuthority);
    typeIntoField(texts.displayNameLabel, "TK");

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(onClosed).toHaveBeenCalledWith("saved", changedAuthority);
    });
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith(
      "/api/v1/admin/authorities/{authority_id}",
      expect.objectContaining({
        method: "PATCH",
        pathParameters: { authority_id: savedAuthority.id },
        body: { display_name: "TK" },
      }),
    );
  });

  it("test_form_sends_null_when_the_description_is_cleared", async () => {
    // Arrange
    const onClosed = renderAuthorityForm(savedAuthority);
    typeIntoField(texts.descriptionLabel, "");

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(onClosed).toHaveBeenCalledWith("saved", savedAuthority);
    });
    expect(getBodies("PATCH")).toEqual([{ description: null }]);
  });

  it("test_form_sends_other_names_when_one_is_removed_and_one_added", async () => {
    // Arrange
    const onClosed = renderAuthorityForm(
      buildAdminAuthority({ alternative_names: ["A", "B"] }),
    );
    fireEvent.click(getButton("Remove other name 1"));
    addAlternativeName(2, "C");

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(onClosed).toHaveBeenCalledWith("saved", savedAuthority);
    });
    expect(getBodies("PATCH")).toEqual([{ alternative_names: ["B", "C"] }]);
  });

  it("test_form_sends_the_new_active_status", async () => {
    // Arrange
    const onClosed = renderAuthorityForm(savedAuthority);
    fireEvent.click(getActiveCheckbox());

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(onClosed).toHaveBeenCalledWith("saved", savedAuthority);
    });
    expect(getBodies("PATCH")).toEqual([{ is_active: false }]);
  });

  it("test_cancel_closes_the_form_without_a_request", () => {
    // Arrange
    const onClosed = renderAuthorityForm(savedAuthority);
    typeIntoField(texts.displayNameLabel, "Typed but not saved");

    // Act
    fireEvent.click(getButton(texts.cancelButton));

    // Assert
    expect(onClosed).toHaveBeenCalledWith("cancelled", savedAuthority);
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });
});

describe("AuthorityForm: rows of other names", () => {
  it("test_add_button_adds_a_row_and_moves_the_focus_into_it", () => {
    // Arrange
    renderAuthorityForm(null);

    // Act
    fireEvent.click(getButton(texts.addAlternativeNameButton));

    // Assert
    const newRow = getInput("Other name 1");
    expect(newRow.getAttribute("lang")).toBe("de");
    expect(document.activeElement).toBe(newRow);
  });

  it("test_remove_button_removes_the_row_and_focuses_the_add_button", () => {
    // Arrange
    renderAuthorityForm(buildAdminAuthority({ alternative_names: ["A", "B"] }));

    // Act
    fireEvent.click(getButton("Remove other name 1"));

    // Assert
    expect(getInput("Other name 1").value).toBe("B");
    expect(screen.queryByLabelText("Other name 2")).toBeNull();
    expect(document.activeElement).toBe(getButton(texts.addAlternativeNameButton));
  });

  it("test_add_button_is_blocked_at_20_names_with_a_hint", () => {
    // Arrange
    renderAuthorityForm(
      buildAdminAuthority({
        alternative_names: Array.from({ length: 20 }, (_, index) => `Name ${index}`),
      }),
    );

    // Assert
    const addButton = getButton(texts.addAlternativeNameButton);
    expect(addButton.disabled).toBe(true);
    expect(screen.getByText(texts.alternativeNamesFullText)).not.toBeNull();

    // Act: removing one name allows adding again.
    fireEvent.click(getButton("Remove other name 20"));

    // Assert
    expect(getButton(texts.addAlternativeNameButton).disabled).toBe(false);
    expect(screen.queryByText(texts.alternativeNamesFullText)).toBeNull();
  });
});

describe("AuthorityForm: checks", () => {
  it("test_failed_submit_shows_summary_with_focus_and_field_errors", async () => {
    // Arrange
    renderAuthorityForm(null);
    addAlternativeName(1, "");

    // Act
    await submitInBrowserOrder(getButton(texts.saveButton));

    // Assert
    const errorSummary = queryErrorSummary();
    expect(document.activeElement).toBe(errorSummary);
    expect(
      screen.getByRole("link", {
        name: `${texts.displayNameLabel}: ${fieldErrorTexts.required}`,
      }),
    ).not.toBeNull();
    expect(
      screen.getByRole("link", {
        name: `Other name 1: ${fieldErrorTexts.required}`,
      }),
    ).not.toBeNull();
    expect(getErrorTextById("authority-display-name-error")).toBe(
      fieldErrorTexts.required,
    );
    expect(getErrorTextById("authority-alternative-names-0-error")).toBe(
      fieldErrorTexts.required,
    );
    expect(getInput(texts.displayNameLabel).getAttribute("aria-invalid")).toBe(
      "true",
    );
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_too_long_description_shows_error_and_summary_link", async () => {
    // Arrange
    renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "Jobcenter");
    typeIntoField(texts.descriptionLabel, "a".repeat(1001));

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(getErrorTextById("authority-description-error")).toBe(
        fieldErrorTexts.too_long,
      );
    });
    expect(
      screen.getByRole("link", {
        name: `${texts.descriptionLabel}: ${fieldErrorTexts.too_long}`,
      }),
    ).not.toBeNull();
  });

  it("test_equal_other_names_show_a_list_error_leading_to_first_name", async () => {
    // Arrange
    renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "Jobcenter");
    addAlternativeName(1, "JC");
    addAlternativeName(2, "jc");

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(getErrorTextById("authority-alternative-names-error")).toBe(
        texts.alternativeNamesDuplicateText,
      );
    });
    const summaryLink = screen.getByRole("link", {
      name: `${texts.alternativeNamesLegend}: ${texts.alternativeNamesDuplicateText}`,
    });
    expect(summaryLink.getAttribute("href")).toBe("#authority-alternative-names-0");
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });
});

describe("AuthorityForm: errors of the server", () => {
  it("test_name_conflict_shows_error_at_name_field_and_in_summary", async () => {
    // Arrange
    answerApiCalls({
      post: async () => {
        throw buildApiError(409, "authority_name_exists");
      },
    });
    const onClosed = renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "Jobcenter");

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(getErrorTextById("authority-display-name-error")).toBe(
        errorTexts.authority_name_exists,
      );
    });
    await waitFor(() => {
      expect(document.activeElement).toBe(queryErrorSummary());
    });
    expect(
      screen.getByRole("link", {
        name: `${texts.displayNameLabel}: ${errorTexts.authority_name_exists}`,
      }),
    ).not.toBeNull();
    expect(onClosed).not.toHaveBeenCalled();
    expect(getInput(texts.displayNameLabel).value).toBe("Jobcenter");
    expect(screen.queryByText(texts.apiErrorTitle)).toBeNull();
  });

  it("test_field_errors_of_the_server_go_to_their_fields", async () => {
    // Arrange
    answerApiCalls({
      post: async () => {
        throw buildValidationError([
          { pointer: "/display_name", code: "too_long", detail: "x" },
          { pointer: "/alternative_names/0", code: "too_short", detail: "x" },
          { pointer: "/alternative_names", code: "invalid_format", detail: "x" },
          { pointer: "/description", code: "unknown_code", detail: "x" },
        ]);
      },
    });
    renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "Jobcenter");
    addAlternativeName(1, "JC");

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(getErrorTextById("authority-display-name-error")).toBe(
        fieldErrorTexts.too_long,
      );
    });
    expect(getErrorTextById("authority-alternative-names-0-error")).toBe(
      fieldErrorTexts.too_short,
    );
    expect(getErrorTextById("authority-alternative-names-error")).toBe(
      texts.alternativeNamesDuplicateText,
    );
    // A code without its own text gets the format text.
    expect(getErrorTextById("authority-description-error")).toBe(
      fieldErrorTexts.invalid_format,
    );
    // The error, then the hint, under each input (spec.md §3.4).
    expectFieldStructure(getInput(texts.displayNameLabel), {
      errorId: "authority-display-name-error",
      hintId: "authority-display-name-hint",
    });
    expectFieldStructure(getInput(texts.descriptionLabel), {
      errorId: "authority-description-error",
      hintId: "authority-description-hint",
    });
    expectFieldStructure(getInput("Other name 1"), {
      errorId: "authority-alternative-names-0-error",
    });
  });

  it("test_error_of_a_missing_row_goes_to_the_list_error", async () => {
    // Arrange
    answerApiCalls({
      post: async () => {
        throw buildValidationError([
          { pointer: "/alternative_names/5", code: "too_long", detail: "x" },
        ]);
      },
    });
    renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "Jobcenter");

    // Act
    pressSave();

    // Assert: the summary link leads to the Add button, as there is no row.
    await waitFor(() => {
      expect(getErrorTextById("authority-alternative-names-error")).toBe(
        fieldErrorTexts.too_long,
      );
    });
    expect(
      screen
        .getByRole("link", {
          name: `${texts.alternativeNamesLegend}: ${fieldErrorTexts.too_long}`,
        })
        .getAttribute("href"),
    ).toBe("#authority-add-alternative-name");
  });

  it("test_other_api_error_shows_alert_and_keeps_typed_values", async () => {
    // Arrange
    answerApiCalls({
      post: async () => {
        throw buildApiError(500, "internal_error");
      },
    });
    renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "Jobcenter");

    // Act
    pressSave();

    // Assert
    const alertTitle = await screen.findByText(texts.apiErrorTitle);
    expect(alertTitle.closest("[role='alert']")?.textContent).toContain(
      errorTexts.internal_error,
    );
    expect(getInput(texts.displayNameLabel).value).toBe("Jobcenter");
    expect(queryErrorSummary()).toBeNull();
  });

  it("test_ended_session_error_shows_no_alert_in_the_form", async () => {
    // Arrange
    answerApiCalls({
      post: async () => {
        throw buildApiError(401, "unauthorized");
      },
    });
    renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "Jobcenter");

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
      expect(getButton(texts.saveButton).getAttribute("aria-busy")).toBeNull();
    });
    expect(screen.queryByText(texts.apiErrorTitle)).toBeNull();
  });

  it("test_deleted_account_error_shows_no_alert_in_the_form", async () => {
    // Arrange
    answerApiCalls({
      post: async () => {
        throw buildApiError(403, "account_deleted");
      },
    });
    renderAuthorityForm(null);
    typeIntoField(texts.displayNameLabel, "Jobcenter");

    // Act
    pressSave();

    // Assert
    await waitFor(() => {
      expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
      expect(getButton(texts.saveButton).getAttribute("aria-busy")).toBeNull();
    });
    expect(screen.queryByText(texts.apiErrorTitle)).toBeNull();
  });

  it("test_edit_error_of_the_server_shows_alert_for_the_patch", async () => {
    // Arrange
    answerApiCalls({
      patch: async () => {
        throw buildApiError(404, "not_found");
      },
    });
    renderAuthorityForm(savedAuthority);
    typeIntoField(texts.displayNameLabel, "TK");

    // Act
    pressSave();

    // Assert
    const alertTitle = await screen.findByText(texts.apiErrorTitle);
    expect(alertTitle.closest("[role='alert']")?.textContent).toContain(
      errorTexts.not_found,
    );
  });
});
