/**
 * Component tests for the profile completion form (SCREENS S-08,
 * UI_DESIGN §11). The form reads its texts with next-intl and the account
 * with TanStack Query, so each test renders it inside both providers with
 * the real message files. The API client, the App Router and the login
 * status are fakes, so no network call is made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ProfileCompletionForm } from "@/features/profile/components/ProfileCompletionForm";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import type { SupportedLocale } from "@/i18n/locale-settings";
import { ApiError, type ApiFieldError } from "@/lib/api/client";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { expectFieldStructure } from "@/tests/support/field-structure";
import { removeGermanTags } from "@/tests/support/message-text";
import { buildOwnAccount } from "@/tests/support/own-account";
import { submitInBrowserOrder } from "@/tests/support/submit-in-browser-order";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, fakeRouter } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  fakeRouter: { replace: vi.fn(), push: vi.fn() },
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

// The form must never navigate; the tests check that the router is unused.
vi.mock("next/navigation", () => ({
  usePathname: () => "/complete-profile",
  useRouter: () => fakeRouter,
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: null,
    getAccessToken: async () => testAccessToken,
  }),
}));

// An invented access token.
const testAccessToken = "invented-access-token";

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// Short names for the English texts the tests look for.
const completeProfileTexts = englishMessages.completeProfile;
const fieldErrorTexts = englishMessages.fieldErrors;
const errorTexts = englishMessages.errors;

// The account before the save, and the answer of the save.
const verifiedAccount = buildOwnAccount("verified", false);
const activeAccount: OwnAccount = {
  ...buildOwnAccount("active", true),
  address: {
    address_line: "Musterstraße 1",
    postal_code: "60311",
    city: "Frankfurt am Main",
  },
};

/** The options the form passes to the mocked `requestApi`. */
type RequestOptions = { method: string; accessToken?: string; body?: unknown };

/**
 * Let the mocked API answer `GET /me` with the given result and `PATCH /me`
 * with another one.
 *
 * @param patchResult - Gives the result of each `PATCH /me` call.
 * @param getResult - Gives the result of each `GET /me` call; the
 *   verified account by default.
 */
function answerApiCalls(
  patchResult: () => Promise<OwnAccount>,
  getResult: () => Promise<OwnAccount> = async () => verifiedAccount,
) {
  fakeApiClient.requestApi.mockImplementation(
    (_path: string, requestOptions: RequestOptions) =>
      requestOptions.method === "PATCH" ? patchResult() : getResult(),
  );
}

/**
 * Give the options of every `PATCH /me` call so far.
 *
 * @returns One item per call: the path and the options.
 */
function getPatchCalls(): Array<[string, RequestOptions]> {
  return (
    fakeApiClient.requestApi.mock.calls as Array<[string, RequestOptions]>
  ).filter(([, requestOptions]) => requestOptions.method === "PATCH");
}

/**
 * Render the form in one UI language, with the verified account already
 * in the cache, as under UserRouteGuard.
 *
 * @param locale - The UI language; English by default.
 * @param cachedAccount - The account in the cache, or null for none.
 * @returns The query client, so a test can read the cache.
 */
function renderProfileCompletionForm(
  locale: SupportedLocale = "en",
  cachedAccount: OwnAccount | null = verifiedAccount,
) {
  // No retries, so a failed request shows its error at once.
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  if (cachedAccount !== null) {
    queryClient.setQueryData(ownAccountQueryKey, cachedAccount);
  }
  const renderResult = render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <ProfileCompletionForm />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return { queryClient, container: renderResult.container };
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

/** Fill every field with a valid invented address. */
function fillValidForm() {
  typeIntoField(completeProfileTexts.addressLineLabel, "Musterstraße 1");
  typeIntoField(completeProfileTexts.postalCodeLabel, "60311");
  typeIntoField(completeProfileTexts.cityLabel, "Frankfurt am Main");
}

/**
 * Give the submit button.
 *
 * @returns The button element.
 */
function getSubmitButton(): HTMLButtonElement {
  return screen.getByRole<HTMLButtonElement>("button", {
    name: completeProfileTexts.submit,
  });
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
 * Give the line with the name and the date of birth in the page head.
 *
 * @param container - The container of the rendered form.
 * @returns The line, or null.
 */
function getIdentityLine(container: HTMLElement): HTMLElement | null {
  return container.querySelector<HTMLElement>('[data-slot="identity-line"]');
}

/**
 * Build an ApiError of `PATCH /api/v1/me`.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param fieldErrors - The `errors` list; empty by default.
 * @returns The error.
 */
function buildProfileApiError(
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
 * @param queryClient - The query client of the rendered form.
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
  fakeRouter.replace.mockReset();
  fakeRouter.push.mockReset();
  answerApiCalls(async () => activeAccount);
});

describe("ProfileCompletionForm", () => {
  it("test_profile_completion_form_shows_title_intro_and_identity", () => {
    // Act
    const { container } = renderProfileCompletionForm();

    // Assert
    const heading = screen.queryByRole("heading", { level: 1 });
    expect(heading).not.toBeNull();
    expect((heading as HTMLElement).textContent).toBe(completeProfileTexts.title);
    // The last word is the accent word (DESIGN_HANDOFF §5).
    expect(heading?.querySelector("em")?.textContent).toBe("profile");
    expect(screen.queryByText(completeProfileTexts.introText)).not.toBeNull();
    expect(getIdentityLine(container)?.textContent).toBe(
      "Name: Rahim Uddin · born 14.05.1990",
    );
  });

  it("test_profile_completion_form_shows_bengali_texts", () => {
    // Act
    const { container } = renderProfileCompletionForm("bn");

    // Assert
    const bengaliTexts = bengaliMessages.completeProfile;
    const heading = screen.queryByRole("heading", { level: 1 });
    expect((heading as HTMLElement).textContent).toBe(bengaliTexts.title);
    expect(getIdentityLine(container)?.textContent).toBe(
      "নাম: Rahim Uddin · জন্ম তারিখ: 14.05.1990",
    );
    expect(
      screen.queryByRole("button", { name: bengaliTexts.submit }),
    ).not.toBeNull();
  });

  it("test_profile_completion_form_marks_german_label_words_in_bengali", () => {
    // Act
    renderProfileCompletionForm("bn");

    // Assert: the whole label is still the accessible name, and only the
    // German words are marked.
    const bengaliTexts = bengaliMessages.completeProfile;
    for (const [labelMessage, germanWords] of [
      [bengaliTexts.addressLineLabel, "Straße und Hausnummer"],
      [bengaliTexts.postalCodeLabel, "Postleitzahl"],
      [bengaliTexts.cityLabel, "Ort"],
    ]) {
      const fieldInput = screen.queryByRole("textbox", {
        name: removeGermanTags(labelMessage),
      });
      expect(fieldInput).not.toBeNull();
      const germanElements = document.querySelectorAll(
        `label[for="${fieldInput?.id}"] [lang="de"]`,
      );
      expect(Array.from(germanElements, (element) => element.textContent)).toEqual(
        [germanWords],
      );
      // Label is a flex row with a gap: a second child would put a space
      // around the German words.
      expect(
        document.querySelector(`label[for="${fieldInput?.id}"]`)?.childNodes,
      ).toHaveLength(1);
    }
  });

  it("test_profile_completion_form_marks_german_words_in_error_summary", async () => {
    // Arrange
    renderProfileCompletionForm("bn");

    // Act
    fireEvent.click(
      screen.getByRole("button", { name: bengaliMessages.completeProfile.submit }),
    );

    // Assert: each link has the full text, with the space after the colon,
    // and marks the German words.
    await waitFor(() => {
      expect(screen.queryAllByRole("link")).toHaveLength(3);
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
        `রাস্তা ও বাড়ির নম্বর (Straße und Hausnummer): ${requiredText}`,
        "Straße und Hausnummer",
      ],
      [`পোস্ট কোড (Postleitzahl): ${requiredText}`, "Postleitzahl"],
      [`শহর (Ort): ${requiredText}`, "Ort"],
    ]);
  });

  it("test_profile_completion_form_sets_identity_values_apart_as_typed", () => {
    // Arrange: characters with a meaning in a message, as the user typed them.
    const { container } = renderProfileCompletionForm("en", {
      ...verifiedAccount,
      first_name: "<b>Rahim</b>",
      last_name: "{lastName}",
    });

    // Assert
    const identityLine = getIdentityLine(container);
    expect(identityLine?.textContent).toBe(
      "Name: <b>Rahim</b> {lastName} · born 14.05.1990",
    );
    expect(
      Array.from(
        identityLine?.querySelectorAll(".text-foreground") ?? [],
        (element) => element.textContent,
      ),
    ).toEqual(["<b>Rahim</b> {lastName}", "14.05.1990"]);
  });

  it("test_profile_completion_form_hides_initials_from_screen_readers", () => {
    // Act
    const { container } = renderProfileCompletionForm();

    // Assert
    const avatar = container.querySelector('[data-slot="initials-avatar"]');
    expect(avatar?.textContent).toBe("RU");
    expect(avatar?.getAttribute("aria-hidden")).toBe("true");
  });

  it("test_profile_completion_form_sets_address_input_attributes", () => {
    // Act
    renderProfileCompletionForm();

    // Assert: the app keeps address-line1 (MEMORY D-316 Q9); only the
    // postal code has a length limit.
    expect(
      [
        completeProfileTexts.addressLineLabel,
        completeProfileTexts.postalCodeLabel,
        completeProfileTexts.cityLabel,
      ].map((labelText) => {
        const fieldInput = getInput(labelText);
        return [
          fieldInput.getAttribute("autocomplete"),
          fieldInput.getAttribute("inputmode"),
          fieldInput.getAttribute("maxlength"),
        ];
      }),
    ).toEqual([
      ["address-line1", null, null],
      ["postal-code", "numeric", "5"],
      ["address-level2", null, null],
    ]);
  });

  it("test_profile_completion_form_renders_nothing_without_account", () => {
    // Arrange: `GET /me` never answers.
    answerApiCalls(
      async () => activeAccount,
      () => new Promise<OwnAccount>(() => {}),
    );

    // Act
    const { container } = renderProfileCompletionForm("en", null);

    // Assert
    expect(container.innerHTML).toBe("");
  });

  it("test_profile_completion_form_marks_address_inputs_as_german", () => {
    // Act
    renderProfileCompletionForm();

    // Assert
    for (const labelText of [
      completeProfileTexts.addressLineLabel,
      completeProfileTexts.postalCodeLabel,
      completeProfileTexts.cityLabel,
    ]) {
      expect(getInput(labelText).getAttribute("lang")).toBe("de");
    }
  });

  it("test_profile_completion_form_submit_empty_focuses_error_summary", async () => {
    // Arrange
    renderProfileCompletionForm();

    // Act: the browser order sends the errors one render after onInvalid.
    await submitInBrowserOrder(getSubmitButton());

    // Assert: one check without retry, so the render order counts.
    const summaryTitle = screen.queryByText(
      completeProfileTexts.errorSummaryTitle,
    );
    expect(summaryTitle).not.toBeNull();
    const errorSummary = (summaryTitle as HTMLElement).closest('[role="alert"]');
    expect(document.activeElement).toBe(errorSummary);
    expect((errorSummary as HTMLElement).querySelectorAll("li")).toHaveLength(3);
    expect(getPatchCalls()).toHaveLength(0);
  });

  it("test_profile_completion_form_marks_invalid_fields_for_screen_readers", async () => {
    // Arrange
    renderProfileCompletionForm();

    // Act
    fireEvent.click(getSubmitButton());

    // Assert: the postal code is described by its error, then its hint;
    // both sit under the input (Design System v2.1 spec.md §3.4).
    const postalCodeInput = getInput(completeProfileTexts.postalCodeLabel);
    await waitFor(() => {
      expect(postalCodeInput.getAttribute("aria-invalid")).toBe("true");
    });
    expectFieldStructure(postalCodeInput, {
      errorId: "profile-completion-postal-code-error",
      hintId: "profile-completion-postal-code-hint",
    });
    expect(
      document.getElementById("profile-completion-postal-code-error")
        ?.textContent,
    ).toBe(fieldErrorTexts.required);
    const cityInput = getInput(completeProfileTexts.cityLabel);
    expect(cityInput.getAttribute("aria-describedby")).toBe(
      "profile-completion-city-error",
    );
  });

  it("test_profile_completion_form_sends_trimmed_address_with_token", async () => {
    // Arrange
    renderProfileCompletionForm();
    typeIntoField(completeProfileTexts.addressLineLabel, "  Musterstraße 1 ");
    typeIntoField(completeProfileTexts.postalCodeLabel, " 60311 ");
    typeIntoField(completeProfileTexts.cityLabel, " Frankfurt am Main  ");

    // Act
    fireEvent.click(getSubmitButton());

    // Assert
    await waitFor(() => {
      expect(getPatchCalls()).toHaveLength(1);
    });
    expect(getPatchCalls()[0]).toStrictEqual([
      "/api/v1/me",
      {
        method: "PATCH",
        accessToken: testAccessToken,
        body: {
          address_line: "Musterstraße 1",
          postal_code: "60311",
          city: "Frankfurt am Main",
        },
      },
    ]);
  });

  it("test_profile_completion_form_writes_answer_into_own_account_cache", async () => {
    // Arrange
    const { queryClient } = renderProfileCompletionForm();
    fillValidForm();

    // Act
    fireEvent.click(getSubmitButton());

    // Assert: the answer is the new account; UserRouteGuard leads on, so
    // the form itself never navigates.
    await waitFor(() => {
      expect(queryClient.getQueryData(ownAccountQueryKey)).toEqual(
        activeAccount,
      );
    });
    expect(fakeRouter.replace).not.toHaveBeenCalled();
    expect(fakeRouter.push).not.toHaveBeenCalled();
  });

  it("test_profile_completion_form_shows_server_field_errors", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildProfileApiError(422, "validation_failed", [
        { pointer: "/postal_code", code: "invalid_format", detail: "Invented." },
      ]);
    });
    renderProfileCompletionForm();
    fillValidForm();

    // Act
    fireEvent.click(getSubmitButton());

    // Assert: the error is at the field, and the summary takes the focus.
    await waitFor(() => {
      expect(
        document.getElementById("profile-completion-postal-code-error")
          ?.textContent,
      ).toBe(fieldErrorTexts.invalid_format);
    });
    const summaryTitle = screen.queryByText(
      completeProfileTexts.errorSummaryTitle,
    );
    const errorSummary = (summaryTitle as HTMLElement).closest('[role="alert"]');
    await waitFor(() => {
      expect(document.activeElement).toBe(errorSummary);
    });
    expect(screen.queryByText(completeProfileTexts.apiErrorTitle)).toBeNull();
  });

  it("test_profile_completion_form_shows_format_text_for_unknown_code", async () => {
    // Arrange: a field error code without its own text.
    answerApiCalls(async () => {
      throw buildProfileApiError(422, "validation_failed", [
        { pointer: "/city", code: "invented_code", detail: "Invented." },
      ]);
    });
    renderProfileCompletionForm();
    fillValidForm();

    // Act
    fireEvent.click(getSubmitButton());

    // Assert
    await waitFor(() => {
      expect(
        document.getElementById("profile-completion-city-error")?.textContent,
      ).toBe(fieldErrorTexts.invalid_format);
    });
  });

  it("test_profile_completion_form_shows_alert_for_unknown_pointer", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildProfileApiError(422, "validation_failed", [
        { pointer: "/first_name", code: "invalid_format", detail: "Invented." },
      ]);
    });
    renderProfileCompletionForm();
    fillValidForm();

    // Act
    fireEvent.click(getSubmitButton());

    // Assert
    expect(
      await screen.findByText(completeProfileTexts.apiErrorTitle),
    ).not.toBeNull();
    expect(screen.queryByText(errorTexts.validation_failed)).not.toBeNull();
    expect(screen.queryByText(completeProfileTexts.errorSummaryTitle)).toBeNull();
  });

  it("test_profile_completion_form_keeps_values_after_network_error", async () => {
    // Arrange
    answerApiCalls(async () => {
      throw buildProfileApiError(0, "network_error");
    });
    renderProfileCompletionForm();
    fillValidForm();

    // Act
    fireEvent.click(getSubmitButton());

    // Assert
    expect(await screen.findByText(errorTexts.network_error)).not.toBeNull();
    expect(getInput(completeProfileTexts.addressLineLabel).value).toBe(
      "Musterstraße 1",
    );
    expect(getInput(completeProfileTexts.postalCodeLabel).value).toBe("60311");
    expect(getInput(completeProfileTexts.cityLabel).value).toBe(
      "Frankfurt am Main",
    );
  });

  it.each([
    [401, "session_expired"],
    [403, "account_deleted"],
  ])(
    "test_profile_completion_form_shows_no_alert_for_ended_session_%s",
    async (status, code) => {
      // Arrange
      answerApiCalls(async () => {
        throw buildProfileApiError(status, code);
      });
      const { queryClient } = renderProfileCompletionForm();
      fillValidForm();

      // Act
      fireEvent.click(getSubmitButton());
      await waitForFailedSave(queryClient);

      // Assert: ExpiredSessionHandler ends the session; no alert here.
      expect(screen.queryByText(completeProfileTexts.apiErrorTitle)).toBeNull();
    },
  );

  it("test_profile_completion_form_disables_button_while_saving", async () => {
    // Arrange: the save never ends.
    answerApiCalls(() => new Promise<OwnAccount>(() => {}));
    renderProfileCompletionForm();
    fillValidForm();

    // Act
    fireEvent.click(getSubmitButton());

    // Assert
    const submitButton = getSubmitButton();
    await waitFor(() => {
      expect(submitButton.getAttribute("aria-busy")).toBe("true");
    });
    expect(submitButton.hasAttribute("data-disabled")).toBe(true);
  });

  it("test_profile_completion_form_ignores_older_own_account_answer", async () => {
    // Arrange: the `GET /me` of the mount stays open until the save is done.
    let answerOlderOwnAccount: (ownAccount: OwnAccount) => void = () => {};
    answerApiCalls(
      async () => activeAccount,
      () =>
        new Promise<OwnAccount>((resolve) => {
          answerOlderOwnAccount = resolve;
        }),
    );
    const { queryClient } = renderProfileCompletionForm();
    fillValidForm();
    fireEvent.click(getSubmitButton());
    await waitFor(() => {
      expect(queryClient.getQueryData(ownAccountQueryKey)).toEqual(
        activeAccount,
      );
    });

    // Act: the older answer arrives after the save.
    await act(async () => {
      answerOlderOwnAccount(verifiedAccount);
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    // Assert
    expect(queryClient.getQueryData(ownAccountQueryKey)).toEqual(activeAccount);
  });
});
