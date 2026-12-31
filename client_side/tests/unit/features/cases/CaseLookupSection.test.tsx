/**
 * Component tests for the lookup of the cases on the home page (SCREENS
 * S-09; PRD C-02, C-03; MEMORY D-357). The API client and the login status
 * are fakes; the answers have the generated types of the API.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import DashboardPage from "@/app/(user)/dashboard/page";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildApiError } from "@/tests/support/api-error";
import {
  benefitCase,
  buildCaseContact,
  buildCaseDetail,
  buildCaseNumber,
  caseListPath,
  healthInsurance,
  insuranceCase,
  jobcenter,
  objectionCase,
  olderRowFields,
} from "@/tests/support/letter-case";
import { buildSubscriptionOverview } from "@/tests/support/subscription-overview";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
}));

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

const texts = englishMessages.caseLookup;
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
const allCases = [benefitCase, objectionCase, insuranceCase];

type Answer = object | Error | Promise<object>;

// What the fake API answers: the list, and the detail of each case id.
let listAnswer: Answer;
let detailAnswers: Record<string, Answer>;
let queryClient: QueryClient;

/** Count the requests of the list so far. */
function countListRequests(): number {
  return fakeApiClient.requestApi.mock.calls.filter(
    ([path]) => path === caseListPath,
  ).length;
}

/** Show the home page. */
function renderHomePage(locale: "en" | "bn" = "en"): void {
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <DashboardPage />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

/** Wait for the section and give it. */
const findSection = () => screen.findByRole("region", { name: texts.title });

/** Give the two choices. */
const getAuthoritySelect = () =>
  screen.getByRole<HTMLSelectElement>("combobox", {
    name: texts.authorityLabel,
  });
const getCaseSelect = () =>
  screen.getByRole<HTMLSelectElement>("combobox", { name: texts.caseLabel });

/** Choose an option by its value, as the browser does. */
function choose(select: HTMLSelectElement, value: string): void {
  act(() => select.focus());
  fireEvent.change(select, { target: { value } });
}

/** Wait for the panel of a case and give it. */
const findPanel = (caseReference: { label: string; value: string }) =>
  screen.findByRole("region", {
    name: `${caseReference.label}: ${caseReference.value}`,
  });

/** Give the text under a label in an element. */
function getValue(container: HTMLElement, label: string): string | undefined {
  return within(container).queryByText(label, { selector: "dt" })
    ?.nextElementSibling?.textContent;
}

/** Let every answer that is ready arrive. */
const waitForAnswers = () =>
  act(() => new Promise<void>((resolve) => setTimeout(resolve, 20)));

beforeEach(() => {
  listAnswer = { items: allCases };
  detailAnswers = Object.fromEntries(
    allCases.map((caseSummary) => [
      caseSummary.id,
      buildCaseDetail(caseSummary),
    ]),
  );
  queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(
    async (
      path: string,
      options: { pathParameters?: { case_id?: string } },
    ) => {
      if (path === "/api/v1/billing/subscription") {
        return buildSubscriptionOverview();
      }
      const answer = await (path === caseListPath
        ? listAnswer
        : detailAnswers[options.pathParameters?.case_id ?? ""]);
      if (answer instanceof Error) {
        throw answer;
      }
      return answer;
    },
  );
});

describe("the choices of the case lookup", () => {
  it("test_section_is_missing_without_any_case", async () => {
    // Arrange
    listAnswer = { items: [] };

    // Act
    renderHomePage();
    await waitForAnswers();

    // Assert
    expect(countListRequests()).toBe(1);
    expect(screen.queryByText(texts.title)).toBeNull();
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("test_section_shows_nothing_while_the_list_loads", async () => {
    // Arrange
    listAnswer = new Promise<object>(() => {});

    // Act
    renderHomePage();
    await waitForAnswers();

    // Assert
    expect(countListRequests()).toBe(1);
    expect(screen.queryByText(texts.title)).toBeNull();
  });

  it("test_choices_lead_from_authority_to_case_to_panel", async () => {
    // Act: the page offers the authorities in the order of the API.
    renderHomePage();
    await findSection();

    // Assert
    expect(
      Array.from(getAuthoritySelect().options).map((option) => option.text),
    ).toEqual([
      texts.authorityPlaceholder,
      jobcenter.display_name,
      healthInsurance.display_name,
    ]);
    expect(screen.queryByRole("combobox", { name: texts.caseLabel })).toBeNull();

    // Act: an authority with two cases.
    choose(getAuthoritySelect(), jobcenter.id);

    // Assert: each case has its label and its number.
    expect(
      Array.from(getCaseSelect().options).map((option) => option.text),
    ).toEqual([
      texts.casePlaceholder,
      "BG-Nummer: 12345//0067890",
      "Aktenzeichen: W 77/26",
    ]);

    // Act
    choose(getCaseSelect(), objectionCase.id);

    // Assert
    const panel = await findPanel(objectionCase.case_reference);
    await within(panel).findByText(texts.currentContactTitle);
    expect(document.activeElement).toBe(getCaseSelect());
  });

  it("test_only_case_is_chosen_already", async () => {
    // Arrange
    listAnswer = { items: [insuranceCase] };

    // Act
    renderHomePage();
    const panel = await findPanel(insuranceCase.case_reference);

    // Assert
    expect(getAuthoritySelect().value).toBe(healthInsurance.id);
    expect(getCaseSelect().value).toBe(insuranceCase.id);
    await within(panel).findByText(texts.currentContactTitle);
    // The page does not take the focus by itself.
    expect(document.activeElement).toBe(document.body);
  });

  it("test_only_case_of_the_chosen_authority_is_chosen_already", async () => {
    // Arrange
    renderHomePage();
    await findSection();

    // Act
    choose(getAuthoritySelect(), healthInsurance.id);

    // Assert
    await findPanel(insuranceCase.case_reference);
    expect(getCaseSelect().value).toBe(insuranceCase.id);
  });

  it("test_another_authority_resets_the_case", async () => {
    // Arrange
    renderHomePage();
    await findSection();
    choose(getAuthoritySelect(), jobcenter.id);
    choose(getCaseSelect(), benefitCase.id);
    await findPanel(benefitCase.case_reference);

    // Act: away and back again.
    choose(getAuthoritySelect(), healthInsurance.id);
    await findPanel(insuranceCase.case_reference);
    choose(getAuthoritySelect(), jobcenter.id);

    // Assert
    expect(getCaseSelect().value).toBe("");
    expect(screen.queryByText(texts.currentContactTitle)).toBeNull();
  });

  it("test_late_answer_of_the_first_case_does_not_show", async () => {
    // Arrange: the first panel still loads.
    const lateAnswer = Promise.withResolvers<object>();
    detailAnswers[benefitCase.id] = lateAnswer.promise;
    renderHomePage();
    await findSection();
    choose(getAuthoritySelect(), jobcenter.id);
    choose(getCaseSelect(), benefitCase.id);
    await screen.findByText(texts.panelLoadingText);

    // Act
    choose(getAuthoritySelect(), healthInsurance.id);
    lateAnswer.resolve(
      buildCaseDetail(benefitCase, {
        contacts: [buildCaseContact({ officer_name: "Herr Spät" })],
      }),
    );
    const panel = await findPanel(insuranceCase.case_reference);
    await waitForAnswers();

    // Assert
    expect(getValue(panel, texts.officerLabel)).toBe("Frau Beispiel");
    expect(screen.queryByText("Herr Spät")).toBeNull();
  });
});

describe("the panel of a case", () => {
  /** Show the page with this case as the only one. */
  async function openPanel(
    changedFields: Parameters<typeof buildCaseDetail>[1],
  ): Promise<HTMLElement> {
    listAnswer = { items: [insuranceCase] };
    detailAnswers[insuranceCase.id] = buildCaseDetail(
      insuranceCase,
      changedFields,
    );
    renderHomePage();
    const panel = await findPanel(insuranceCase.case_reference);
    await within(panel).findByText(texts.currentContactTitle);
    return panel;
  }

  it("test_panel_shows_contact_and_number_with_their_letters", async () => {
    // Act
    const panel = await openPanel({
      reference_numbers: [
        buildCaseNumber({ source_letter_date: "2026-10-02" }),
      ],
    });

    // Assert
    expect(getValue(panel, texts.departmentLabel)).toBe("Familienversicherung");
    expect(getValue(panel, texts.officerLabel)).toBe("Frau Beispiel");
    expect(getValue(panel, texts.addressLabel)).toBe(
      "Muster-Krankenkasse\n20099 Hamburg",
    );
    expect(
      within(panel)
        .getByRole("link", { name: "040 1234 0" })
        .getAttribute("href"),
    ).toBe("tel:04012340");
    expect(
      within(panel)
        .getByRole("link", { name: "service@kasse.example" })
        .getAttribute("href"),
    ).toBe("mailto:service@kasse.example");
    // The contact and the number come from two different letters.
    expect(
      within(panel).queryByText("From the letter of 12.11.2026"),
    ).not.toBeNull();
    expect(getValue(panel, "Versichertennummer")).toBe(
      "A123456789From the letter of 02.10.2026",
    );
    // No page of one letter and no new letter yet (T-242, T-422).
    expect(within(panel).getAllByRole("link")).toHaveLength(2);
    expect(within(panel).queryByRole("button")).toBeNull();
  });

  it("test_panel_shows_both_current_numbers_of_one_kind", async () => {
    // Act
    const panel = await openPanel({
      reference_numbers: [
        buildCaseNumber(),
        buildCaseNumber({ value: "B987654321" }),
      ],
    });

    // Assert
    expect(
      within(panel)
        .getAllByText("Versichertennummer", { selector: "dt" })
        .map((label) => label.nextElementSibling?.textContent),
    ).toEqual([
      "A123456789From the letter of 12.11.2026",
      "B987654321From the letter of 12.11.2026",
    ]);
  });

  it("test_panel_names_a_letter_without_a_date", async () => {
    // Act
    const panel = await openPanel({
      contacts: [buildCaseContact({ source_letter_date: null })],
      reference_numbers: [buildCaseNumber({ source_letter_date: null })],
    });

    // Assert
    expect(within(panel).getAllByText(texts.sourceWithoutDateText)).toHaveLength(
      2,
    );
    expect(panel.textContent).not.toMatch(/null|undefined|Invalid/);
  });

  it("test_panel_says_that_there_is_no_contact", async () => {
    // Act
    const panel = await openPanel({ contacts: [] });

    // Assert
    expect(within(panel).queryByText(texts.noContactText)).not.toBeNull();
    expect(getValue(panel, texts.phoneLabel)).toBeUndefined();
    expect(getValue(panel, "Versichertennummer")).toContain("A123456789");
  });

  it("test_panel_shows_only_values_that_exist", async () => {
    // Act: only an older letter has a phone number.
    const panel = await openPanel({
      contacts: [
        buildCaseContact({ phone: null, email: null, address: null }),
        buildCaseContact({ ...olderRowFields, department: null }),
      ],
    });

    // Assert
    expect(getValue(panel, texts.officerLabel)).toBe("Frau Beispiel");
    expect(getValue(panel, texts.phoneLabel)).toBeUndefined();
    expect(getValue(panel, texts.emailLabel)).toBeUndefined();
    expect(getValue(panel, texts.addressLabel)).toBeUndefined();

    // Act: the older details have it.
    fireEvent.click(
      within(panel).getByRole("button", { name: texts.olderButton }),
    );

    // Assert
    expect(getValue(panel, texts.phoneLabel)).toBe("040 1234 0");
  });

  it("test_older_details_are_closed_first_and_marked_as_older", async () => {
    // Act
    const panel = await openPanel({
      contacts: [
        buildCaseContact(),
        buildCaseContact({ ...olderRowFields, officer_name: "Herr Vorher" }),
      ],
      reference_numbers: [
        buildCaseNumber(),
        buildCaseNumber({ ...olderRowFields, value: "A000000001" }),
      ],
    });

    // Assert
    const olderButton = within(panel).getByRole("button", {
      name: texts.olderButton,
    });
    expect(olderButton.getAttribute("aria-expanded")).toBe("false");
    expect(within(panel).queryByText("Herr Vorher")).toBeNull();
    expect(within(panel).queryByText("A000000001")).toBeNull();

    // Act
    act(() => olderButton.focus());
    fireEvent.click(olderButton);

    // Assert
    expect(olderButton.getAttribute("aria-expanded")).toBe("true");
    const olderDetails = document.getElementById(
      olderButton.getAttribute("aria-controls") ?? "",
    );
    expect(olderDetails).not.toBeNull();
    const olderPart = within(olderDetails as HTMLElement);
    expect(olderPart.queryByText("Herr Vorher")).not.toBeNull();
    expect(olderPart.queryByText("A000000001")).not.toBeNull();
    expect(olderPart.queryByText("Frau Beispiel")).toBeNull();
    // Every older row has the mark and its letter.
    expect(olderPart.getAllByText(texts.olderBadge)).toHaveLength(2);
    expect(
      olderPart.getAllByText("From the letter of 05.03.2026"),
    ).toHaveLength(2);
    expect(document.activeElement).toBe(olderButton);
  });

  it("test_values_show_as_text_and_never_as_html", async () => {
    // Act
    const panel = await openPanel({
      contacts: [
        buildCaseContact({
          department: "<img src=x onerror=alert(1)>",
          phone: "javascript:alert(1)",
          email: "a@kasse.example?subject=x",
        }),
      ],
    });

    // Assert
    expect(getValue(panel, texts.departmentLabel)).toBe(
      "<img src=x onerror=alert(1)>",
    );
    expect(panel.querySelector("img")).toBeNull();
    expect(within(panel).queryByRole("link")).toBeNull();
  });

  it("test_german_values_have_the_german_language", async () => {
    // Act
    const panel = await openPanel({});

    // Assert
    for (const germanText of [
      "Familienversicherung",
      "Frau Beispiel",
      "Versichertennummer",
      "A123456789",
    ]) {
      expect(
        within(panel).getByText(germanText).closest("[lang]")?.getAttribute(
          "lang",
        ),
        germanText,
      ).toBe("de");
    }
    for (const option of [
      getAuthoritySelect().options[0],
      getCaseSelect().options[0],
    ]) {
      expect(option.lang).toBe("de");
    }
  });
});

describe("the errors of the case lookup", () => {
  it("test_list_error_shows_a_small_card_and_a_new_try_works", async () => {
    // Arrange
    listAnswer = buildApiError(503, "service_unavailable");
    renderHomePage();
    const section = await findSection();
    expect(within(section).getByRole("alert").textContent).toContain(
      texts.loadErrorTitle,
    );
    // The other cards work.
    expect(await screen.findByRole("progressbar")).not.toBeNull();

    // Act
    listAnswer = { items: allCases };
    const retryButton = within(section).getByRole("button", {
      name: texts.retryButton,
    });
    act(() => retryButton.focus());
    fireEvent.click(retryButton);

    // Assert: the button is gone, so the title has the focus.
    await waitFor(() => {
      expect(screen.queryByRole("alert")).toBeNull();
      expect(document.activeElement?.textContent).toBe(texts.title);
    });
    expect(getAuthoritySelect()).not.toBeNull();
  });

  it("test_focus_goes_to_the_page_title_when_no_case_is_found", async () => {
    // Arrange
    listAnswer = buildApiError(503, "service_unavailable");
    renderHomePage();
    const section = await findSection();
    const retryButton = within(section).getByRole("button", {
      name: texts.retryButton,
    });

    // Act: the new try finds no case, so the section goes away.
    listAnswer = { items: [] };
    act(() => retryButton.focus());
    fireEvent.click(retryButton);

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(texts.title)).toBeNull();
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { level: 1 }),
      );
    });
  });

  it("test_user_without_a_case_sees_no_error_of_a_later_load", async () => {
    // Arrange
    listAnswer = { items: [] };
    renderHomePage();
    await waitForAnswers();

    // Act
    listAnswer = buildApiError(503, "service_unavailable");
    await act(() => queryClient.invalidateQueries({ queryKey: ["cases"] }));

    // Assert
    expect(countListRequests()).toBe(2);
    expect(screen.queryByText(texts.title)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("test_panel_error_stays_in_the_panel_and_a_new_try_works", async () => {
    // Arrange
    listAnswer = { items: [insuranceCase] };
    detailAnswers[insuranceCase.id] = buildApiError(503, "service_unavailable");
    renderHomePage();
    const panel = await findPanel(insuranceCase.case_reference);
    const alert = await within(panel).findByRole("alert");
    expect(alert.textContent).toContain(texts.panelErrorTitle);

    // Act
    detailAnswers[insuranceCase.id] = buildCaseDetail(insuranceCase);
    const retryButton = within(panel).getByRole("button", {
      name: texts.retryButton,
    });
    act(() => retryButton.focus());
    fireEvent.click(retryButton);

    // Assert
    await within(panel).findByText(texts.currentContactTitle);
    await waitFor(() => {
      expect(within(panel).queryByRole("alert")).toBeNull();
      expect(document.activeElement?.textContent).toBe(
        "Versichertennummer: A123456789",
      );
    });
  });

  it("test_gone_case_gives_a_message_and_a_new_list", async () => {
    // Arrange
    renderHomePage();
    await findSection();
    choose(getAuthoritySelect(), jobcenter.id);
    detailAnswers[benefitCase.id] = buildApiError(404, "not_found");

    // Act: the list of the page is old.
    choose(getCaseSelect(), benefitCase.id);

    // Assert: the message, and the only other case is chosen now.
    await waitFor(() => {
      expect(screen.queryByText(texts.goneTitle)).not.toBeNull();
    });
    await findPanel(objectionCase.case_reference);
    expect(
      Array.from(getCaseSelect().options).map((option) => option.value),
    ).toEqual([objectionCase.id]);
    await waitFor(() => {
      expect(countListRequests()).toBe(2);
    });
    expect(document.activeElement).toBe(getCaseSelect());

    // Act: the next choice removes the message.
    choose(getAuthoritySelect(), healthInsurance.id);

    // Assert
    expect(screen.queryByText(texts.goneTitle)).toBeNull();
  });

  it("test_gone_last_case_leaves_its_message_and_asks_only_once", async () => {
    // Arrange: the new list still names the case.
    listAnswer = { items: [insuranceCase] };
    detailAnswers[insuranceCase.id] = buildApiError(404, "not_found");

    // Act
    renderHomePage();
    const section = await findSection();
    await waitFor(() => {
      expect(within(section).queryByText(texts.goneTitle)).not.toBeNull();
    });
    await waitForAnswers();

    // Assert: no loop, and no empty choice.
    expect(countListRequests()).toBe(2);
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(4);
    expect(screen.queryByRole("combobox")).toBeNull();
  });
});

describe("the texts of the case lookup", () => {
  it("test_screen_reader_hears_of_the_panel_after_a_choice", async () => {
    // Arrange
    renderHomePage();
    const section = await findSection();
    const loadedText = "The details of BG-Nummer: 12345//0067890 are shown.";
    const queryStatusTexts = () =>
      within(section)
        .queryAllByRole("status")
        .map((region) => region.textContent);
    expect(queryStatusTexts()).not.toContain(loadedText);

    // Act
    choose(getAuthoritySelect(), jobcenter.id);
    choose(getCaseSelect(), benefitCase.id);

    // Assert
    await waitFor(() => {
      expect(queryStatusTexts()).toContain(loadedText);
    });
  });

  it("test_page_that_opens_with_a_panel_says_nothing_by_itself", async () => {
    // Arrange
    listAnswer = { items: [insuranceCase] };

    // Act
    renderHomePage();
    const panel = await findPanel(insuranceCase.case_reference);
    await within(panel).findByText(texts.currentContactTitle);

    // Assert
    const section = await findSection();
    expect(
      within(section)
        .queryAllByRole("status")
        .map((region) => region.textContent)
        .join(""),
    ).toBe("");
  });

  it("test_section_shows_the_bengali_texts", async () => {
    // Arrange
    listAnswer = { items: [insuranceCase] };

    // Act
    renderHomePage("bn");
    const panel = await findPanel(insuranceCase.case_reference);
    await within(panel).findByText(
      bengaliMessages.caseLookup.currentContactTitle,
    );

    // Assert
    const title = screen.getByRole("heading", {
      name: "আপনার চলমান বিষয় (Vorgang)",
    });
    expect(title.querySelector('[lang="de"]')?.textContent).toBe("Vorgang");
    expect(
      screen.queryByRole("combobox", { name: "চলমান বিষয় (Vorgang)" }),
    ).not.toBeNull();
    expect(getValue(panel, "Versichertennummer")).toBe(
      "A12345678912.11.2026 তারিখের চিঠি থেকে",
    );
  });

  it("test_no_personal_value_stands_in_a_query_key", async () => {
    // Arrange
    listAnswer = { items: [insuranceCase] };

    // Act
    renderHomePage();
    await findPanel(insuranceCase.case_reference);

    // Assert: before the list is there, no case is chosen (null).
    const caseQueryKeys = queryClient
      .getQueryCache()
      .getAll()
      .map((query) => query.queryKey)
      .filter(([firstPart]) => firstPart === "cases");
    expect(caseQueryKeys).toEqual([
      ["cases", "list"],
      ["cases", "detail", null],
      ["cases", "detail", insuranceCase.id],
    ]);
  });
});
