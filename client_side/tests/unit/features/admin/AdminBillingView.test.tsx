/**
 * Component tests for the admin billing page (SCREENS S-22; PRD AD-09;
 * MEMORY D-353): the cards, and the filters that apply together.
 */
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AdminInvoice } from "@/features/admin/admin-list-types";
import { AdminBillingView } from "@/features/admin/components/AdminBillingView";
import { formatPriceAmount } from "@/features/billing/subscription-display";
import englishMessages from "@/messages/en.json";
import {
  buildAdminInvoice,
  buildAdminListPage,
  draftInvoiceFields,
} from "@/tests/support/admin-lists";
import { buildApiError } from "@/tests/support/api-error";
import {
  findAdminListCard,
  getAdminListValues,
  missingValueText,
  renderAdminListView,
} from "@/tests/support/render-admin-list";

// The mock is created before vi.mock runs, so the factory can use it.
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

const texts = englishMessages.adminBilling;
const listTexts = englishMessages.adminLists;

/** The options that the view passes to the mocked `requestApi`. */
type RequestOptions = {
  queryParameters: Record<string, string | number | undefined>;
};

// The invoices of the fake server; it does not filter.
let serverInvoices: AdminInvoice[] = [];

/** Give the query of every request, without the empty values. */
function getSentQueries(): Record<string, unknown>[] {
  return (
    fakeApiClient.requestApi.mock.calls as Array<[string, RequestOptions]>
  ).map(([, options]) =>
    // JSON leaves out undefined, like the real address does.
    JSON.parse(JSON.stringify(options.queryParameters)),
  );
}

/** Set the value of the field with the given label. */
function changeField(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

/** Press the button with the given name. */
function pressButton(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

beforeEach(() => {
  serverInvoices = [buildAdminInvoice(1)];
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(
    async (_path: string, { queryParameters }: RequestOptions) =>
      buildAdminListPage(serverInvoices, Number(queryParameters.page)),
  );
});

describe("AdminBillingView: list", () => {
  it("test_card_shows_every_value_of_an_invoice", async () => {
    renderAdminListView(<AdminBillingView />);
    const card = await findAdminListCard("INVENTED-0001");
    expect(getAdminListValues(card)).toEqual([
      "C-000123",
      formatPriceAmount(499, "EUR"),
      texts.statusPaid,
      englishMessages.subscription.paymentMethodPaypal,
      "01.12.2026",
      "02.12.2026",
    ]);
  });

  it("test_card_of_a_draft_shows_draft_and_missing_values", async () => {
    serverInvoices = [buildAdminInvoice(1, draftInvoiceFields)];
    renderAdminListView(<AdminBillingView />);
    const card = await findAdminListCard(texts.statusDraft);
    expect(getAdminListValues(card)).toEqual([
      "C-000123",
      formatPriceAmount(499, "EUR"),
      texts.statusDraft,
      missingValueText,
      missingValueText,
      missingValueText,
    ]);
  });

  it("test_open_invoice_shows_its_issue_date_and_no_paid_date", async () => {
    serverInvoices = [
      buildAdminInvoice(1, { invoice_status: "open", paid_at: null }),
    ];
    renderAdminListView(<AdminBillingView />);
    const card = await findAdminListCard("INVENTED-0001");
    expect(getAdminListValues(card).slice(-2)).toEqual([
      "01.12.2026",
      missingValueText,
    ]);
  });

  it.each([
    ["open", texts.statusOpen],
    ["uncollectible", texts.statusUncollectible],
    ["void", texts.statusVoid],
    ["added_by_a_newer_server", texts.statusUnknown],
  ])("test_invoice_status_%s_has_its_own_text", async (status, expected) => {
    serverInvoices = [
      buildAdminInvoice(1, {
        invoice_status: status as AdminInvoice["invoice_status"],
      }),
    ];
    renderAdminListView(<AdminBillingView />);
    const card = await findAdminListCard("INVENTED-0001");
    expect(getAdminListValues(card)[2]).toBe(expected);
  });

  it("test_two_drafts_show_as_two_cards", async () => {
    serverInvoices = [
      buildAdminInvoice(1, draftInvoiceFields),
      buildAdminInvoice(2, draftInvoiceFields),
    ];
    renderAdminListView(<AdminBillingView />);
    await screen.findByText("Found: 2");
    expect(
      screen.getAllByRole("heading", { level: 2, name: texts.statusDraft }),
    ).toHaveLength(2);
  });
});

describe("AdminBillingView: filters", () => {
  it("test_filters_apply_together_with_one_button", async () => {
    renderAdminListView(<AdminBillingView />);
    await findAdminListCard("INVENTED-0001");
    changeField(texts.statusLabel, "paid");
    changeField(listTexts.periodFromLabel, "01.12.2026");
    changeField(listTexts.periodToLabel, "31.12.2026");
    await act(async () => {});
    expect(getSentQueries()).toEqual([{ page: 1 }]);

    pressButton(listTexts.applyFiltersButton);
    await waitFor(() => {
      expect(getSentQueries()).toEqual([
        { page: 1 },
        {
          invoice_status: "paid",
          from: "2026-12-01",
          to: "2026-12-31",
          page: 1,
        },
      ]);
    });
  });

  it("test_clear_empties_every_field_and_shows_all", async () => {
    renderAdminListView(<AdminBillingView />);
    await findAdminListCard("INVENTED-0001");
    changeField(texts.statusLabel, "void");
    changeField(listTexts.periodToLabel, "31.12.2026");
    serverInvoices = [];
    pressButton(listTexts.applyFiltersButton);
    await screen.findByText(texts.emptyFilterText);

    serverInvoices = [buildAdminInvoice(1)];
    pressButton(listTexts.clearFiltersButton);
    await findAdminListCard("INVENTED-0001");
    expect(getSentQueries().at(-1)).toEqual({ page: 1 });
    for (const label of [
      texts.statusLabel,
      listTexts.periodFromLabel,
      listTexts.periodToLabel,
    ]) {
      expect(screen.getByLabelText<HTMLInputElement>(label).value).toBe("");
    }
  });

  it.each([
    ["1.12.2026", "", listTexts.periodFormatText],
    ["31.02.2026", "", listTexts.periodDateText],
    ["", "01.01.2101", listTexts.periodRangeText],
    ["02.12.2026", "01.12.2026", listTexts.periodOrderText],
  ])(
    "test_wrong_period_'%s'_to_'%s'_shows_an_error_and_sends_nothing",
    async (from, to, errorText) => {
      renderAdminListView(<AdminBillingView />);
      await findAdminListCard("INVENTED-0001");
      changeField(listTexts.periodFromLabel, from);
      changeField(listTexts.periodToLabel, to);
      pressButton(listTexts.applyFiltersButton);

      const summary = await screen.findByRole("alert");
      expect(summary.textContent).toContain(errorText);
      await waitFor(() => {
        expect(document.activeElement).toBe(summary);
      });
      expect(getSentQueries()).toHaveLength(1);
    },
  );

  it("test_period_hint_says_that_the_day_is_included", async () => {
    renderAdminListView(<AdminBillingView />);
    await findAdminListCard("INVENTED-0001");
    expect(screen.getAllByText(listTexts.periodHint)).toHaveLength(2);
    expect(listTexts.periodHint).toContain("This day is included.");
  });

  it("test_try_again_sends_the_same_filters", async () => {
    renderAdminListView(<AdminBillingView />);
    await findAdminListCard("INVENTED-0001");
    fakeApiClient.requestApi.mockRejectedValueOnce(
      buildApiError(500, "internal_error"),
    );
    changeField(texts.statusLabel, "open");
    pressButton(listTexts.applyFiltersButton);
    await screen.findByRole("alert");
    pressButton(listTexts.retryButton);
    await findAdminListCard("INVENTED-0001");
    expect(getSentQueries().slice(1)).toEqual([
      { invoice_status: "open", page: 1 },
      { invoice_status: "open", page: 1 },
    ]);
  });
});
