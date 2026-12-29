/**
 * Component tests for the audit log page (SCREENS S-24; PRD AD-13; MEMORY
 * D-353): the cards with their details, and the filters.
 */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AuditLogEntry } from "@/features/admin/admin-list-types";
import { AdminAuditLogView } from "@/features/admin/components/AdminAuditLogView";
import englishMessages from "@/messages/en.json";
import {
  buildAdminListPage,
  buildAuditLogEntry,
  firstAdmin,
  secondAdmin,
} from "@/tests/support/admin-lists";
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

const texts = englishMessages.adminAuditLog;
const listTexts = englishMessages.adminLists;

/** The options that the view passes to the mocked `requestApi`. */
type RequestOptions = {
  queryParameters: Record<string, string | number | undefined>;
};

// The entries of the fake server.
let serverEntries: AuditLogEntry[] = [];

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

/** Give the button that shows only the entries of an admin. */
function getOnlyAdminButton(customerNumber: string): HTMLElement {
  return screen.getByRole("button", {
    name: `${texts.onlyAdminButton}: ${customerNumber}`,
  });
}

beforeEach(() => {
  serverEntries = [buildAuditLogEntry(1)];
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(
    async (_path: string, { queryParameters }: RequestOptions) =>
      buildAdminListPage(
        serverEntries.filter(
          (entry) =>
            queryParameters.admin_user_id === undefined ||
            entry.admin_user_id === queryParameters.admin_user_id,
        ),
        Number(queryParameters.page),
      ),
  );
});

describe("AdminAuditLogView: list", () => {
  it("test_card_shows_the_time_in_berlin_with_seconds", async () => {
    renderAdminListView(<AdminAuditLogView />);
    const card = await findAdminListCard("Authorities: changed");
    expect(getAdminListValues(card)).toEqual([
      "28.12.2026, 09:05:07",
      "C-000001",
      "9a1b0000-0000-4000-8000-000000000001",
    ]);
    // Read only: only the details and the filter have a button.
    expect(within(card).getAllByRole("button")).toHaveLength(2);
  });

  it("test_unknown_table_shows_its_raw_name_and_no_target_a_dash", async () => {
    serverEntries = [
      buildAuditLogEntry(1, {
        target_table: "plan_prices",
        target_id: null,
        action_type: "view",
        change_details: null,
      }),
    ];
    renderAdminListView(<AdminAuditLogView />);
    const card = await findAdminListCard("plan_prices: viewed");
    expect(getAdminListValues(card)[2]).toBe(missingValueText);
    // Without details there is nothing to open.
    expect(
      within(card).queryByRole("button", { name: texts.detailsButton }),
    ).toBeNull();
  });

  it("test_unknown_action_shows_its_raw_name", async () => {
    serverEntries = [
      buildAuditLogEntry(1, {
        action_type: "restore" as AuditLogEntry["action_type"],
      }),
    ];
    renderAdminListView(<AdminAuditLogView />);
    await findAdminListCard("Authorities: restore");
  });

  it("test_details_open_and_close_and_show_plain_text", async () => {
    serverEntries = [
      buildAuditLogEntry(1, {
        change_details: {
          is_active: { old: null, new: true },
          title: { old: "", new: "<img src=x>" },
          other_names: { old: [], new: ["TK", "Techniker"] },
        },
      }),
    ];
    renderAdminListView(<AdminAuditLogView />);
    const card = await findAdminListCard("Authorities: changed");
    const detailsButton = within(card).getByRole("button", {
      name: texts.detailsButton,
    });
    expect(detailsButton.getAttribute("aria-expanded")).toBe("false");

    fireEvent.click(detailsButton);
    expect(detailsButton.getAttribute("aria-expanded")).toBe("true");
    expect(getAdminListValues(card).slice(3)).toEqual([
      missingValueText,
      texts.valueYes,
      texts.valueEmptyText,
      "<img src=x>",
      texts.valueEmptyList,
      "TKTechniker",
    ]);
    expect(card.querySelector("img")).toBeNull();

    fireEvent.click(detailsButton);
    expect(getAdminListValues(card)).toHaveLength(3);
  });

  it("test_empty_log_shows_its_text", async () => {
    serverEntries = [];
    renderAdminListView(<AdminAuditLogView />);
    await screen.findByText(texts.emptyText);
  });
});

describe("AdminAuditLogView: filters", () => {
  it("test_filters_apply_together_with_one_button", async () => {
    renderAdminListView(<AdminAuditLogView />);
    await findAdminListCard("Authorities: changed");
    changeField(texts.actionLabel, "update");
    changeField(texts.tableLabel, "authorities");
    changeField(listTexts.periodFromLabel, "28.12.2026");
    changeField(listTexts.periodToLabel, "28.12.2026");
    await act(async () => {});
    expect(getSentQueries()).toHaveLength(1);

    fireEvent.click(
      screen.getByRole("button", { name: listTexts.applyFiltersButton }),
    );
    await waitFor(() => {
      expect(getSentQueries().at(-1)).toEqual({
        action_type: "update",
        target_table: "authorities",
        from: "2026-12-28",
        to: "2026-12-28",
        page: 1,
      });
    });
    expect(getSentQueries()).toHaveLength(2);
  });

  it("test_only_this_admin_filters_by_the_admin_of_the_entry", async () => {
    // Arrange: two admins, so a wrong id shows the wrong entries.
    serverEntries = [
      buildAuditLogEntry(1),
      buildAuditLogEntry(2, { ...secondAdmin, target_table: "users" }),
    ];
    renderAdminListView(<AdminAuditLogView />);
    await findAdminListCard("Users: changed");

    // Act
    fireEvent.click(getOnlyAdminButton(secondAdmin.admin_customer_number));

    // Assert
    await waitFor(() => {
      expect(getSentQueries()).toHaveLength(2);
    });
    expect(getSentQueries().at(-1)).toEqual({
      admin_user_id: secondAdmin.admin_user_id,
      page: 1,
    });
    await screen.findByText("Found: 1");
    expect(
      screen.queryByText("Only the admin C-000002 is shown."),
    ).not.toBeNull();
    // Its own button has nothing to do now, but keeps the focus.
    expect(
      getOnlyAdminButton(secondAdmin.admin_customer_number).getAttribute(
        "aria-disabled",
      ),
    ).toBe("true");
  });

  it("test_apply_filters_keeps_the_filter_for_one_admin", async () => {
    // Arrange: the list shows only the second admin.
    serverEntries = [buildAuditLogEntry(1), buildAuditLogEntry(2, secondAdmin)];
    renderAdminListView(<AdminAuditLogView />);
    await screen.findByText("Found: 2");
    fireEvent.click(getOnlyAdminButton(secondAdmin.admin_customer_number));
    await screen.findByText("Found: 1");

    // Act
    changeField(texts.actionLabel, "update");
    fireEvent.click(
      screen.getByRole("button", { name: listTexts.applyFiltersButton }),
    );

    // Assert
    await waitFor(() => {
      expect(getSentQueries()).toHaveLength(3);
    });
    expect(getSentQueries().at(-1)).toEqual({
      admin_user_id: secondAdmin.admin_user_id,
      action_type: "update",
      page: 1,
    });
    expect(
      screen.queryByText("Only the admin C-000002 is shown."),
    ).not.toBeNull();
  });

  it("test_admin_filter_can_be_removed_and_the_title_gets_the_focus", async () => {
    serverEntries = [buildAuditLogEntry(1), buildAuditLogEntry(2, secondAdmin)];
    renderAdminListView(<AdminAuditLogView />);
    await screen.findByText("Found: 2");
    fireEvent.click(getOnlyAdminButton(firstAdmin.admin_customer_number));
    await screen.findByText("Found: 1");

    fireEvent.click(screen.getByRole("button", { name: texts.allAdminsButton }));
    await screen.findByText("Found: 2");
    expect(getSentQueries().at(-1)).toEqual({ page: 1 });
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { level: 1 }),
    );
  });

  it("test_clear_filters_removes_the_admin_too", async () => {
    serverEntries = [buildAuditLogEntry(1), buildAuditLogEntry(2, secondAdmin)];
    renderAdminListView(<AdminAuditLogView />);
    await screen.findByText("Found: 2");
    fireEvent.click(getOnlyAdminButton(firstAdmin.admin_customer_number));
    await screen.findByText("Found: 1");

    fireEvent.click(
      screen.getByRole("button", { name: listTexts.clearFiltersButton }),
    );
    await screen.findByText("Found: 2");
    expect(
      screen.queryByRole("button", { name: texts.allAdminsButton }),
    ).toBeNull();
  });
});
