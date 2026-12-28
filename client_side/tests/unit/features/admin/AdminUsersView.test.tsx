/**
 * Component tests for the admin users page (SCREENS S-21; PRD AD-08; MEMORY
 * D-353). Each request writes an audit entry, so the tests count them.
 */
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Activity } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AdminUser } from "@/features/admin/admin-list-types";
import { AdminUsersView } from "@/features/admin/components/AdminUsersView";
import { createQueryClient } from "@/lib/query-client";
import englishMessages from "@/messages/en.json";
import { buildAdminListPage, buildAdminUser } from "@/tests/support/admin-lists";
import { buildApiError } from "@/tests/support/api-error";
import {
  findAdminListCard,
  getAdminListValues,
  missingValueText,
  renderAdminListView,
  wrapAdminListView,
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

const texts = englishMessages.adminUsers;
const listTexts = englishMessages.adminLists;
const subscriptionTexts = englishMessages.subscription;

/** The options that the view passes to the mocked `requestApi`. */
type RequestOptions = {
  queryParameters: { search?: string; page: number };
};

// The accounts of the fake server.
let serverUsers: AdminUser[] = [];

/** Give the query of every request so far. */
function getSentQueries(): RequestOptions["queryParameters"][] {
  return (
    fakeApiClient.requestApi.mock.calls as Array<[string, RequestOptions]>
  ).map(([, options]) => options.queryParameters);
}

/** Give the search field. */
function getSearchField(): HTMLInputElement {
  return screen.getByLabelText<HTMLInputElement>(texts.searchLabel);
}

/** Type a text into the search field. */
function typeSearch(text: string) {
  fireEvent.change(getSearchField(), { target: { value: text } });
}

/** Press the search button. */
function pressSearch() {
  fireEvent.click(screen.getByRole("button", { name: texts.searchButton }));
}

/** Build many accounts, so the list has several pages. */
function buildManyUsers(count: number): AdminUser[] {
  return Array.from({ length: count }, (_value, index) =>
    buildAdminUser(index + 1),
  );
}

beforeEach(() => {
  serverUsers = [buildAdminUser(1)];
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(
    async (_path: string, { queryParameters }: RequestOptions) =>
      buildAdminListPage(
        serverUsers.filter((user) =>
          user.customer_number.startsWith(queryParameters.search ?? ""),
        ),
        queryParameters.page,
      ),
  );
});

describe("AdminUsersView: list", () => {
  it("test_card_shows_every_value_of_an_account", async () => {
    renderAdminListView(<AdminUsersView />);
    const card = await findAdminListCard("C-000001");
    expect(getAdminListValues(card)).toEqual([
      "person1@example.test",
      "Amina Rahman1",
      texts.accountActive,
      subscriptionTexts.statusActive,
      "12",
      "9",
      "01.12.2026",
    ]);
  });

  it("test_card_of_a_purged_account_shows_a_missing_value", async () => {
    serverUsers = [
      buildAdminUser(1, {
        email: null,
        first_name: null,
        last_name: null,
        account_status: "purged",
        subscription_status: null,
      }),
    ];
    renderAdminListView(<AdminUsersView />);
    const card = await findAdminListCard("C-000001");
    expect(getAdminListValues(card).slice(0, 4)).toEqual([
      missingValueText,
      missingValueText,
      texts.accountPurged,
      texts.neverSubscribed,
    ]);
  });

  it.each([
    ["trialing", subscriptionTexts.statusTrial],
    ["active", subscriptionTexts.statusActive],
    ["past_due", subscriptionTexts.statusPastDue],
    ["canceled", subscriptionTexts.statusCanceled],
    ["expired", subscriptionTexts.statusExpired],
    [null, texts.neverSubscribed],
    ["paused_by_a_newer_server", subscriptionTexts.statusUnknown],
  ])("test_subscription_%s_has_its_own_text", async (status, expectedText) => {
    serverUsers = [
      buildAdminUser(1, {
        subscription_status: status as AdminUser["subscription_status"],
      }),
    ];
    renderAdminListView(<AdminUsersView />);
    const card = await findAdminListCard("C-000001");
    expect(getAdminListValues(card)[3]).toBe(expectedText);
  });

  it.each([
    ["registered", texts.accountRegistered],
    ["verified", texts.accountVerified],
    ["deleted", texts.accountDeleted],
    ["frozen_by_a_newer_server", texts.accountUnknown],
  ])("test_account_status_%s_has_its_own_text", async (status, expectedText) => {
    serverUsers = [
      buildAdminUser(1, {
        account_status: status as AdminUser["account_status"],
      }),
    ];
    renderAdminListView(<AdminUsersView />);
    const card = await findAdminListCard("C-000001");
    expect(getAdminListValues(card)[2]).toBe(expectedText);
  });

  it("test_view_shows_a_loading_text_and_then_the_empty_text", async () => {
    serverUsers = [];
    renderAdminListView(<AdminUsersView />);
    expect(screen.queryByText(listTexts.loadingText)).not.toBeNull();
    await screen.findByText(texts.emptyText);
    expect(screen.queryByText(listTexts.loadingText)).toBeNull();
  });
});

describe("AdminUsersView: search", () => {
  it("test_typing_sends_nothing_and_enter_sends_the_trimmed_text", async () => {
    serverUsers = buildManyUsers(21);
    renderAdminListView(<AdminUsersView />);
    await findAdminListCard("C-000001");
    fireEvent.click(screen.getByRole("button", { name: listTexts.nextPageButton }));
    await findAdminListCard("C-000021");

    typeSearch("  C-00001 ");
    fireEvent.blur(getSearchField());
    await act(async () => {});
    expect(getSentQueries()).toHaveLength(2);

    // The Enter key submits the form.
    fireEvent.submit(getSearchField());
    await screen.findByText("Found: 10");
    expect(getSentQueries()).toEqual([
      { search: undefined, page: 1 },
      { search: undefined, page: 2 },
      { search: "C-00001", page: 1 },
    ]);
  });

  it("test_empty_search_shows_all_accounts_again", async () => {
    serverUsers = buildManyUsers(3);
    renderAdminListView(<AdminUsersView />);
    await findAdminListCard("C-000001");
    typeSearch("C-000002");
    pressSearch();
    await screen.findByText("Found: 1");
    typeSearch("   ");
    pressSearch();
    await screen.findByText("Found: 3");
    expect(getSentQueries().at(-1)).toEqual({ search: undefined, page: 1 });
  });

  it("test_same_search_again_sends_nothing", async () => {
    renderAdminListView(<AdminUsersView />);
    await findAdminListCard("C-000001");
    pressSearch();
    await act(async () => {});
    expect(getSentQueries()).toHaveLength(1);
  });

  it.each(["a", "a".repeat(255)])(
    "test_search_of_a_wrong_length_shows_an_error_%#",
    async (text) => {
      renderAdminListView(<AdminUsersView />);
      await findAdminListCard("C-000001");
      typeSearch(text);
      pressSearch();
      const summary = await screen.findByRole("alert");
      expect(summary.textContent).toContain(texts.searchLengthText);
      await waitFor(() => {
        expect(document.activeElement).toBe(summary);
      });
      expect(getSearchField().getAttribute("aria-invalid")).toBe("true");
      expect(getSentQueries()).toHaveLength(1);
    },
  );

  it("test_no_result_has_its_own_text", async () => {
    renderAdminListView(<AdminUsersView />);
    await findAdminListCard("C-000001");
    typeSearch("nobody");
    pressSearch();
    await screen.findByText(texts.emptySearchText);
  });

  it("test_search_form_cannot_put_the_text_into_the_address", async () => {
    renderAdminListView(<AdminUsersView />);
    await findAdminListCard("C-000001");
    const field = getSearchField();
    expect(field.getAttribute("name")).toBeNull();
    expect(field.form?.method).toBe("post");
    expect(field.getAttribute("autocomplete")).toBe("off");
    expect(field.getAttribute("spellcheck")).toBe("false");
  });
});

describe("AdminUsersView: requests", () => {
  it("test_focus_and_reconnect_load_nothing_again", async () => {
    renderAdminListView(<AdminUsersView />);
    await findAdminListCard("C-000001");
    await act(async () => {
      window.dispatchEvent(new Event("visibilitychange"));
      window.dispatchEvent(new Event("offline"));
      window.dispatchEvent(new Event("online"));
    });
    expect(getSentQueries()).toHaveLength(1);
  });

  it.each([
    ["403", buildApiError(403, "forbidden"), "forbidden"],
    ["422", buildApiError(422, "validation_failed"), "validation_failed"],
    ["429", buildApiError(429, "rate_limited"), "rate_limited"],
    ["500", buildApiError(500, "internal_error"), "internal_error"],
  ] as const)(
    "test_error_%s_shows_once_and_try_again_loads",
    async (_name, error, code) => {
      fakeApiClient.requestApi.mockRejectedValueOnce(error);
      renderAdminListView(<AdminUsersView />);
      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toContain(listTexts.listErrorTitle);
      expect(alert.textContent).toContain(englishMessages.errors[code]);
      // No request is sent again by itself.
      expect(getSentQueries()).toHaveLength(1);

      const retryButton = screen.getByRole("button", {
        name: listTexts.retryButton,
      });
      retryButton.focus();
      fireEvent.click(retryButton);
      await findAdminListCard("C-000001");
      expect(getSentQueries()).toHaveLength(2);
      await waitFor(() => {
        expect(document.activeElement).toBe(
          screen.getByRole("heading", { level: 1 }),
        );
      });
    },
  );

  it("test_old_list_stays_while_another_page_loads", async () => {
    serverUsers = buildManyUsers(21);
    renderAdminListView(<AdminUsersView />);
    await findAdminListCard("C-000001");
    let releaseAnswer = () => {};
    fakeApiClient.requestApi.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          releaseAnswer = () => {
            resolve(buildAdminListPage(serverUsers, 2));
          };
        }),
    );
    fireEvent.click(screen.getByRole("button", { name: listTexts.nextPageButton }));
    const list = screen.getByRole("list", { name: texts.listLabel });
    await waitFor(() => {
      expect(list.getAttribute("aria-busy")).toBe("true");
    });
    expect(screen.queryByText("C-000001")).not.toBeNull();
    await act(async () => {
      releaseAnswer();
    });
    await findAdminListCard("C-000021");
  });

  it("test_missing_page_goes_to_the_last_page", async () => {
    serverUsers = buildManyUsers(21);
    renderAdminListView(<AdminUsersView />);
    await findAdminListCard("C-000001");
    serverUsers = buildManyUsers(5);
    fireEvent.click(screen.getByRole("button", { name: listTexts.nextPageButton }));
    await screen.findByText("Page 1 of 1");
    expect(getSentQueries().map(({ page }) => page)).toEqual([1, 2, 1]);
  });

  it("test_left_page_keeps_no_data_and_opens_with_one_request", async () => {
    // Arrange: Next.js keeps a page that the user left in an Activity.
    const queryClient = createQueryClient();
    const buildPage = (mode: "visible" | "hidden") =>
      wrapAdminListView(
        <Activity mode={mode}>
          <AdminUsersView />
        </Activity>,
        queryClient,
      );
    const { container, rerender } = render(buildPage("visible"));
    await findAdminListCard("C-000001");
    typeSearch("person1@example.test");

    // Act: the admin goes to another page.
    rerender(buildPage("hidden"));

    // Assert: no name, no email and no search text stays.
    await waitFor(() => {
      expect(container.innerHTML).not.toContain("example.test");
    });
    await waitFor(() => {
      expect(queryClient.getQueryCache().getAll()).toEqual([]);
    });

    rerender(buildPage("visible"));
    await findAdminListCard("C-000001");
    expect(getSearchField().value).toBe("");
    expect(getSentQueries()).toHaveLength(2);
  });
});
