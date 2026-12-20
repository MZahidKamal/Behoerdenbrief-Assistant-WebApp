/**
 * Component tests for the admin authorities page content (SCREENS S-17;
 * PRD AD-01): the list, the empty state, opening and closing the form, the
 * status texts, the focus after each action, and activate and deactivate.
 * The view reads its texts with next-intl and its data with TanStack Query,
 * so each test renders it inside both providers with the real message
 * files. The API is a small fake server in this file: it keeps a list,
 * and answers `GET`, `POST` and `PATCH` like API_DESIGN §5.2.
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
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AdminAuthoritiesView } from "@/features/admin/components/AdminAuthoritiesView";
import {
  getEditButtonId,
  getToggleButtonId,
} from "@/features/admin/components/AuthorityList";
import type {
  AdminAuthority,
  AuthorityChangeRequest,
  AuthorityCreateRequest,
} from "@/features/admin/authority-types";
import { adminAuthorityListQueryKey } from "@/features/admin/hooks/useAdminAccessCheck";
import type { SupportedLocale } from "@/i18n/locale-settings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildAdminAuthority } from "@/tests/support/admin-authority";
import { buildApiError } from "@/tests/support/api-error";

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
const texts = englishMessages.adminAuthorities;

const techniker = buildAdminAuthority();
const jobcenter = buildAdminAuthority({
  id: "9a1b0000-0000-4000-8000-000000000002",
  display_name: "Jobcenter Frankfurt am Main",
  description: null,
  alternative_names: [],
  is_active: false,
});

// The list of the fake server, and a failure it gives once for a method.
let serverItems: AdminAuthority[] = [];
let nextFailure: { method: string; error: Error } | null = null;
let pendingMethod: string | null = null;

/** The options the view passes to the mocked `requestApi`. */
type RequestOptions = {
  method: string;
  body?: unknown;
  pathParameters?: { authority_id: string };
};

/** The fake server: answers each request from `serverItems`. */
function answerApiCalls() {
  fakeApiClient.requestApi.mockImplementation(
    async (_path: string, requestOptions: RequestOptions) => {
      const { method, body, pathParameters } = requestOptions;
      if (method === pendingMethod) {
        return new Promise(() => {});
      }
      if (nextFailure !== null && nextFailure.method === method) {
        const { error } = nextFailure;
        nextFailure = null;
        throw error;
      }
      if (method === "GET") {
        return { items: serverItems };
      }
      if (method === "POST") {
        const createRequest = body as AuthorityCreateRequest;
        const createdAuthority = buildAdminAuthority({
          id: "9a1b0000-0000-4000-8000-000000000003",
          display_name: createRequest.display_name,
          description: createRequest.description ?? null,
          alternative_names: createRequest.alternative_names ?? [],
          is_active: createRequest.is_active,
        });
        serverItems = [...serverItems, createdAuthority];
        return createdAuthority;
      }
      const changeRequest = body as AuthorityChangeRequest;
      const changedAuthority = {
        ...(serverItems.find(
          (authority) => authority.id === pathParameters?.authority_id,
        ) as AdminAuthority),
        ...(changeRequest as Partial<AdminAuthority>),
      };
      serverItems = serverItems.map((authority) =>
        authority.id === changedAuthority.id ? changedAuthority : authority,
      );
      return changedAuthority;
    },
  );
}

/**
 * Render the view in one UI language with the list already known, as under
 * AdminRouteGuard.
 *
 * @param authorities - The authorities of the fake server.
 * @param locale - The UI language; English by default.
 * @returns The query client.
 */
function renderView(
  authorities: AdminAuthority[],
  locale: SupportedLocale = "en",
) {
  serverItems = authorities;
  // No retries, so a failed request shows its error at once. The seeded list
  // is fresh, so only a reload after a change sends a `GET`.
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: Infinity },
      mutations: { retry: false },
    },
  });
  queryClient.setQueryData(adminAuthorityListQueryKey, { items: authorities });
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <AdminAuthoritiesView />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return queryClient;
}

/** Give a button by its visible name. */
function getButton(buttonName: string): HTMLButtonElement {
  return screen.getByRole<HTMLButtonElement>("button", { name: buttonName });
}

/** Give the method of every request the view sent so far, in order. */
function getRequestMethods(): string[] {
  return (
    fakeApiClient.requestApi.mock.calls as Array<[string, RequestOptions]>
  ).map(([, requestOptions]) => requestOptions.method);
}

/** Give the text of the status line. */
function getStatusText(): string {
  return (
    screen
      .getAllByRole("status")
      .map((status) => status.textContent ?? "")
      .join("") ?? ""
  );
}

/** Give the card headings in order. */
function getCardNames(): Array<string | null> {
  return screen
    .queryAllByRole("heading", { level: 2 })
    .map((heading) => heading.textContent);
}

/** Type a value into the field with the given label. */
function typeIntoField(labelText: string, value: string) {
  fireEvent.change(screen.getByLabelText<HTMLInputElement>(labelText), {
    target: { value },
  });
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  serverItems = [];
  nextFailure = null;
  pendingMethod = null;
  answerApiCalls();
});

describe("AdminAuthoritiesView: reading", () => {
  it("test_view_shows_a_loading_text_while_the_list_is_not_known", () => {
    // Arrange
    pendingMethod = "GET";
    const queryClient = new QueryClient();
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={queryClient}>
          <AdminAuthoritiesView />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert
    expect(screen.getByText(texts.loadingText)).not.toBeNull();
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
  });

  it("test_view_sends_no_request_when_the_known_list_is_shown", async () => {
    // Arrange: a normal query client, so the known list counts as old.
    const queryClient = new QueryClient();
    queryClient.setQueryData(adminAuthorityListQueryKey, { items: [techniker] });

    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={queryClient}>
          <AdminAuthoritiesView />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    // Assert
    expect(screen.getByRole("list", { name: texts.listLabel })).not.toBeNull();
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_view_shows_title_texts_new_button_and_the_list", () => {
    // Act
    renderView([techniker, jobcenter]);

    // Assert
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
      texts.title,
    );
    expect(screen.getByText(texts.introText)).not.toBeNull();
    expect(screen.getByText(texts.noDeleteText)).not.toBeNull();
    expect(getButton(texts.newButton)).not.toBeNull();
    expect(getCardNames()).toEqual([
      "Techniker Krankenkasse (TK)",
      "Jobcenter Frankfurt am Main",
    ]);
    expect(getStatusText()).toBe("");
  });

  it("test_view_shows_an_empty_text_when_there_is_no_authority", () => {
    // Act
    renderView([]);

    // Assert
    expect(screen.getByText(texts.emptyText)).not.toBeNull();
    expect(screen.queryByRole("list")).toBeNull();
    expect(getButton(texts.newButton)).not.toBeNull();
  });

  it("test_view_shows_bengali_texts", () => {
    // Act
    renderView([techniker], "bn");

    // Assert
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
      bengaliMessages.adminAuthorities.title,
    );
    expect(
      screen.getByRole("button", {
        name: bengaliMessages.adminAuthorities.newButton,
      }),
    ).not.toBeNull();
  });
});

describe("AdminAuthoritiesView: the form", () => {
  it("test_new_button_opens_the_form_in_place_of_the_list", () => {
    // Arrange
    renderView([techniker]);

    // Act
    fireEvent.click(getButton(texts.newButton));

    // Assert
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe(
      texts.createTitle,
    );
    expect(screen.queryByRole("list", { name: texts.listLabel })).toBeNull();
    expect(screen.queryByRole("button", { name: texts.newButton })).toBeNull();
  });

  it("test_cancel_returns_to_the_list_and_focuses_the_new_button", () => {
    // Arrange
    renderView([techniker]);
    fireEvent.click(getButton(texts.newButton));

    // Act
    fireEvent.click(getButton(texts.cancelButton));

    // Assert
    expect(document.activeElement).toBe(getButton(texts.newButton));
    expect(getCardNames()).toEqual(["Techniker Krankenkasse (TK)"]);
    expect(getStatusText()).toBe("");
  });

  it("test_saving_a_new_authority_shows_it_with_a_status_text", async () => {
    // Arrange
    renderView([techniker]);
    fireEvent.click(getButton(texts.newButton));
    typeIntoField(texts.displayNameLabel, "Jobcenter Offenbach");

    // Act
    fireEvent.click(getButton(texts.saveButton));

    // Assert
    await waitFor(() => {
      expect(getStatusText()).toBe("“Jobcenter Offenbach” was added.");
    });
    expect(getCardNames()).toEqual([
      "Techniker Krankenkasse (TK)",
      "Jobcenter Offenbach",
    ]);
    await waitFor(() => {
      expect(document.activeElement).toBe(getButton(texts.newButton));
    });
  });

  it("test_edit_button_opens_the_form_for_that_authority", () => {
    // Arrange
    renderView([techniker, jobcenter]);

    // Act
    fireEvent.click(
      screen.getByRole("button", { name: "Edit Jobcenter Frankfurt am Main" }),
    );

    // Assert
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe(
      texts.editTitle,
    );
    expect(
      screen.getByLabelText<HTMLInputElement>(texts.displayNameLabel).value,
    ).toBe("Jobcenter Frankfurt am Main");
  });

  it("test_saving_an_edit_shows_new_values_and_focuses_its_edit_button", async () => {
    // Arrange
    renderView([techniker, jobcenter]);
    fireEvent.click(
      screen.getByRole("button", { name: "Edit Jobcenter Frankfurt am Main" }),
    );
    typeIntoField(texts.displayNameLabel, "Jobcenter Frankfurt");

    // Act
    fireEvent.click(getButton(texts.saveButton));

    // Assert
    await waitFor(() => {
      expect(getStatusText()).toBe("“Jobcenter Frankfurt” was saved.");
    });
    expect(getCardNames()).toEqual([
      "Techniker Krankenkasse (TK)",
      "Jobcenter Frankfurt",
    ]);
    await waitFor(() => {
      expect(document.activeElement).toBe(
        document.getElementById(getEditButtonId(jobcenter.id)),
      );
    });
  });

  it("test_saving_an_edit_without_a_change_says_nothing_changed", async () => {
    // Arrange
    renderView([techniker]);
    fireEvent.click(
      screen.getByRole("button", { name: "Edit Techniker Krankenkasse (TK)" }),
    );

    // Act
    fireEvent.click(getButton(texts.saveButton));

    // Assert
    await waitFor(() => {
      expect(getStatusText()).toBe(texts.noChangesText);
    });
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_opening_a_form_removes_the_old_status_text", async () => {
    // Arrange
    renderView([techniker]);
    fireEvent.click(
      screen.getByRole("button", { name: "Edit Techniker Krankenkasse (TK)" }),
    );
    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(getStatusText()).toBe(texts.noChangesText);
    });

    // Act
    fireEvent.click(getButton(texts.newButton));

    // Assert
    expect(getStatusText()).toBe("");
  });
});

describe("AdminAuthoritiesView: activate and deactivate", () => {
  it("test_deactivate_sends_patch_and_keeps_the_focus_on_the_button", async () => {
    // Arrange
    renderView([techniker]);
    const toggleButton = getButton("Deactivate Techniker Krankenkasse (TK)");
    toggleButton.focus();

    // Act
    fireEvent.click(toggleButton);

    // Assert
    await waitFor(() => {
      expect(getStatusText()).toBe("“Techniker Krankenkasse (TK)” is now inactive.");
    });
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith(
      "/api/v1/admin/authorities/{authority_id}",
      expect.objectContaining({
        method: "PATCH",
        pathParameters: { authority_id: techniker.id },
        body: { is_active: false },
      }),
    );
    const newToggleButton = getButton("Activate Techniker Krankenkasse (TK)");
    expect(document.activeElement).toBe(newToggleButton);
    expect(screen.getByText(texts.statusInactive)).not.toBeNull();
  });

  it("test_activate_sends_patch_and_tells_the_authority_is_active", async () => {
    // Arrange
    renderView([jobcenter]);

    // Act
    fireEvent.click(getButton("Activate Jobcenter Frankfurt am Main"));

    // Assert
    await waitFor(() => {
      expect(getStatusText()).toBe("“Jobcenter Frankfurt am Main” is now active.");
    });
    expect(
      document.getElementById(getToggleButtonId(jobcenter.id))?.textContent,
    ).toBe(texts.deactivateButton);
  });

  it("test_toggle_shows_busy_button_while_the_request_runs", async () => {
    // Arrange
    pendingMethod = "PATCH";
    renderView([techniker, jobcenter]);

    // Act
    fireEvent.click(getButton("Deactivate Techniker Krankenkasse (TK)"));

    // Assert
    await waitFor(() => {
      expect(
        document
          .getElementById(getToggleButtonId(techniker.id))
          ?.getAttribute("aria-busy"),
      ).toBe("true");
    });
    expect(
      (document.getElementById(getToggleButtonId(jobcenter.id)) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
  });

  it("test_toggle_error_shows_an_alert_and_a_new_form_removes_it", async () => {
    // Arrange
    nextFailure = { method: "PATCH", error: buildApiError(500, "internal_error") };
    renderView([techniker]);

    // Act
    fireEvent.click(getButton("Deactivate Techniker Krankenkasse (TK)"));

    // Assert
    const alertTitle = await screen.findByText(texts.toggleErrorTitle);
    expect(alertTitle.closest("[role='alert']")?.textContent).toContain(
      englishMessages.errors.internal_error,
    );
    expect(getStatusText()).toBe("");

    // Act: a new form removes the error.
    fireEvent.click(getButton(texts.newButton));
    fireEvent.click(getButton(texts.cancelButton));

    // Assert
    expect(screen.queryByText(texts.toggleErrorTitle)).toBeNull();
  });

  it("test_toggle_with_ended_session_shows_no_alert", async () => {
    // Arrange
    nextFailure = { method: "PATCH", error: buildApiError(401, "unauthorized") };
    renderView([techniker]);

    // Act
    fireEvent.click(getButton("Deactivate Techniker Krankenkasse (TK)"));

    // Assert
    await waitFor(() => {
      expect(
        document
          .getElementById(getToggleButtonId(techniker.id))
          ?.getAttribute("aria-busy"),
      ).toBeNull();
    });
    expect(screen.queryByText(texts.toggleErrorTitle)).toBeNull();
  });

  it("test_toggle_with_deleted_account_shows_no_alert", async () => {
    // Arrange
    nextFailure = {
      method: "PATCH",
      error: buildApiError(403, "account_deleted"),
    };
    renderView([techniker]);

    // Act
    fireEvent.click(getButton("Deactivate Techniker Krankenkasse (TK)"));

    // Assert: a 403 checks the admin access again with a new `GET`.
    await waitFor(() => {
      expect(getRequestMethods()).toEqual(["PATCH", "GET"]);
    });
    expect(screen.queryByText(texts.toggleErrorTitle)).toBeNull();
  });

  it("test_toggle_refused_with_403_checks_the_admin_access_again", async () => {
    // Arrange
    nextFailure = { method: "PATCH", error: buildApiError(403, "mfa_required") };
    renderView([techniker]);

    // Act
    fireEvent.click(getButton("Deactivate Techniker Krankenkasse (TK)"));

    // Assert
    await waitFor(() => {
      expect(getRequestMethods()).toEqual(["PATCH", "GET"]);
    });
  });
});
