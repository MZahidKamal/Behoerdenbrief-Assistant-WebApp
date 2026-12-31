/**
 * Component tests for the MCP access tokens page (SCREENS S-23; PRD AD-14;
 * MEMORY D-354): the cards, the form, the dialog with the secret, and the
 * question before a revoke.
 */
import type { QueryClient } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Activity, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  McpAccessToken,
  McpAccessTokenCreateRequest,
} from "@/features/admin/admin-list-types";
import { AdminMcpTokensView } from "@/features/admin/components/AdminMcpTokensView";
import { ApiError } from "@/lib/api/client";
import englishMessages from "@/messages/en.json";
import {
  buildAdminListPage,
  buildMcpAccessToken,
  inventedFullToken,
} from "@/tests/support/admin-lists";
import { buildApiError } from "@/tests/support/api-error";
import {
  findAdminListCard,
  getAdminListValues,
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

const texts = englishMessages.adminMcpTokens;
const listTexts = englishMessages.adminLists;

/** The options that the view passes to the mocked `requestApi`. */
type RequestOptions = {
  method: "GET" | "POST";
  queryParameters?: { page?: number };
  pathParameters?: { mcp_access_token_id: string };
  body?: McpAccessTokenCreateRequest;
  signal?: AbortSignal;
};

// The tokens of the fake server, the newest first.
let serverTokens: McpAccessToken[] = [];
const createOnServer = vi.fn();
const revokeOnServer = vi.fn();

/** Give the number of list requests so far. */
function countListRequests(): number {
  return (
    fakeApiClient.requestApi.mock.calls as Array<[string, RequestOptions]>
  ).filter(([, options]) => options.method === "GET").length;
}

/** Set the value of the field with the given label. */
function changeField(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

/** Press the button with the given name. */
function pressButton(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

/**
 * Render the view on a page that can be left. Next.js keeps a left page
 * hidden in the document with React Activity.
 *
 * @returns The query client, and a function that shows or hides the page.
 */
function renderPageToLeave() {
  let changeMode: (mode: "visible" | "hidden") => void = () => {};
  function PageToLeave() {
    const [mode, setMode] = useState<"visible" | "hidden">("visible");
    changeMode = setMode;
    return (
      <Activity mode={mode}>
        <AdminMcpTokensView />
      </Activity>
    );
  }
  const queryClient = renderAdminListView(<PageToLeave />);
  return {
    queryClient,
    setPageMode: (mode: "visible" | "hidden") => act(() => changeMode(mode)),
  };
}

/** Create a token for a partner and wait for the dialog with it. */
async function createToken(partnerName = "Invented partner 9") {
  changeField(texts.partnerLabel, partnerName);
  pressButton(texts.createButton);
  return screen.findByRole("dialog", { name: texts.tokenDialogTitle });
}

/** Give every place outside the page that could keep the secret. */
function readHiddenPlaces(queryClient: QueryClient): string {
  return JSON.stringify([
    queryClient.getQueryCache().getAll().map((query) => [query.queryKey, query.state]),
    queryClient.getMutationCache().getAll().map((mutation) => mutation.state),
    { ...localStorage },
    { ...sessionStorage },
    window.location.href,
    window.history.state,
    document.title,
  ]);
}

/** Give the hidden places and the page itself, as one text. */
function readEveryPlace(queryClient: QueryClient): string {
  return JSON.stringify([
    readHiddenPlaces(queryClient),
    document.documentElement.outerHTML,
    [...document.querySelectorAll("input")].map((input) => input.value),
  ]);
}

/** Give the browser a clipboard, or none. */
function setClipboard(clipboard: { writeText: () => Promise<void> } | undefined) {
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: clipboard,
  });
}

beforeEach(() => {
  serverTokens = [buildMcpAccessToken(1)];
  createOnServer.mockReset();
  createOnServer.mockImplementation(async ({ body }: RequestOptions) => {
    const newToken = buildMcpAccessToken(9, {
      partner_name: body?.partner_name,
      expires_at: body?.expires_at ?? null,
    });
    serverTokens = [newToken, ...serverTokens];
    return { ...newToken, token: inventedFullToken };
  });
  revokeOnServer.mockReset();
  revokeOnServer.mockImplementation(async ({ pathParameters }: RequestOptions) => {
    serverTokens = serverTokens.map((token) =>
      token.id === pathParameters?.mcp_access_token_id
        ? { ...token, is_valid: false, revoked_at: "2026-12-29T09:00:00Z" }
        : token,
    );
  });
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(
    async (path: string, options: RequestOptions) => {
      if (options.method === "GET") {
        return buildAdminListPage(serverTokens, options.queryParameters?.page);
      }
      return path.endsWith("/revoke")
        ? revokeOnServer(options)
        : createOnServer(options);
    },
  );
  setClipboard({ writeText: vi.fn(async () => {}) });
});

afterEach(() => {
  vi.useRealTimers();
  Reflect.deleteProperty(navigator, "clipboard");
});

describe("AdminMcpTokensView: list", () => {
  it("test_card_shows_every_value_of_a_token", async () => {
    serverTokens = [
      buildMcpAccessToken(1, {
        // The start of 1 January in Berlin: the last whole day is before it.
        expires_at: "2027-12-31T23:00:00Z",
        last_used_at: "2026-12-29T07:15:00Z",
      }),
    ];
    renderAdminListView(<AdminMcpTokensView />);
    const card = await findAdminListCard("Invented partner 1");
    expect(getAdminListValues(card)).toEqual([
      texts.statusValid,
      "prefix-1",
      "28.12.2026, 09:05",
      "End of 31.12.2027",
      "29.12.2026, 08:15",
    ].map((value) => expect.stringContaining(value)));
  });

  it("test_card_shows_no_expiry_and_never_used", async () => {
    renderAdminListView(<AdminMcpTokensView />);
    const card = await findAdminListCard("Invented partner 1");
    expect(getAdminListValues(card).slice(3)).toEqual([
      texts.noExpiryText,
      texts.neverUsedText,
    ]);
  });

  it("test_expiry_inside_a_day_shows_its_date_and_time", async () => {
    serverTokens = [
      buildMcpAccessToken(1, { expires_at: "2027-12-31T11:30:00Z" }),
    ];
    renderAdminListView(<AdminMcpTokensView />);
    const card = await findAdminListCard("Invented partner 1");
    expect(getAdminListValues(card)[3]).toContain("31.12.2027, 12:30");
  });

  it.each([
    ["valid", { is_valid: true }, texts.statusValid, true],
    ["expired", { is_valid: false }, texts.statusExpired, true],
    [
      "revoked",
      { is_valid: false, revoked_at: "2026-12-28T10:00:00Z" },
      texts.statusRevoked,
      false,
    ],
  ])(
    "test_%s_token_shows_its_state_and_can_be_revoked_or_not",
    async (_state, changedFields, stateText, hasRevokeButton) => {
      serverTokens = [buildMcpAccessToken(1, changedFields)];
      renderAdminListView(<AdminMcpTokensView />);
      const card = await findAdminListCard("Invented partner 1");
      expect(getAdminListValues(card)[0]).toBe(stateText);
      expect(within(card).queryAllByRole("button")).toHaveLength(
        hasRevokeButton ? 1 : 0,
      );
    },
  );

  it("test_state_comes_from_the_server_and_not_from_the_clock", async () => {
    // Arrange: for this browser the first expiry is long ago, and the second
    // one is still far away.
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2030-06-01T10:00:00Z") });
    serverTokens = [
      buildMcpAccessToken(1, { expires_at: "2027-01-31T23:00:00Z" }),
      buildMcpAccessToken(2, {
        expires_at: "2031-01-31T23:00:00Z",
        is_valid: false,
      }),
    ];
    renderAdminListView(<AdminMcpTokensView />);
    const firstCard = await findAdminListCard("Invented partner 1");
    const secondCard = await findAdminListCard("Invented partner 2");
    expect(getAdminListValues(firstCard)[0]).toBe(texts.statusValid);
    expect(getAdminListValues(secondCard)[0]).toBe(texts.statusExpired);
  });

  it("test_empty_list_shows_its_text_and_the_form", async () => {
    serverTokens = [];
    renderAdminListView(<AdminMcpTokensView />);
    await screen.findByText(texts.emptyText);
    expect(screen.queryByLabelText(texts.partnerLabel)).not.toBeNull();
  });
});

describe("AdminMcpTokensView: form", () => {
  it.each([
    ["normal_day", "30.06.2027", "2027-06-30T22:00:00Z"],
    ["start_of_summer_time", "28.03.2027", "2027-03-28T22:00:00Z"],
    ["start_of_winter_time", "31.10.2027", "2027-10-31T23:00:00Z"],
    ["latest_day", "31.12.2100", "2100-12-31T23:00:00Z"],
  ])(
    "test_last_day_is_sent_and_shown_again_for_the_%s",
    async (_name, dayText, expiresAt) => {
      renderAdminListView(<AdminMcpTokensView />);
      await findAdminListCard("Invented partner 1");
      changeField(texts.lastDayLabel, dayText);
      await createToken();
      expect(createOnServer.mock.calls[0][0].body).toEqual({
        partner_name: "Invented partner 9",
        expires_at: expiresAt,
      });
      // The page behind the open dialog is hidden for screen readers.
      await waitFor(() => {
        expect(document.body.textContent).toContain(`End of ${dayText}`);
      });
    },
  );

  it("test_name_is_trimmed_and_no_day_sends_no_expiry", async () => {
    renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    await createToken("  Invented partner 9  ");
    expect(createOnServer.mock.calls[0][0].body).toEqual({
      partner_name: "Invented partner 9",
      expires_at: null,
    });
  });

  it("test_today_in_berlin_is_allowed_shortly_after_midnight", async () => {
    // 00:30 on 30 December in Berlin, still 29 December in UTC.
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-29T23:30:00Z") });
    renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    changeField(texts.lastDayLabel, "30.12.2026");
    await createToken();
    expect(createOnServer.mock.calls[0][0].body.expires_at).toBe(
      "2026-12-30T23:00:00Z",
    );
  });

  it.each([
    ["", "", englishMessages.fieldErrors.required],
    ["   ", "", englishMessages.fieldErrors.required],
    ["x".repeat(101), "", englishMessages.fieldErrors.too_long],
    ["Partner", "1.1.2027", listTexts.periodFormatText],
    ["Partner", "31.02.2027", listTexts.periodDateText],
    // The day before today in Berlin.
    ["Partner", "29.12.2026", texts.lastDayRangeText],
    ["Partner", "01.01.2101", texts.lastDayRangeText],
  ])(
    "test_wrong_input_'%s'_'%s'_shows_an_error_and_sends_nothing",
    async (partnerName, lastDay, errorText) => {
      vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-29T23:30:00Z") });
      renderAdminListView(<AdminMcpTokensView />);
      await findAdminListCard("Invented partner 1");
      changeField(texts.partnerLabel, partnerName);
      changeField(texts.lastDayLabel, lastDay);
      pressButton(texts.createButton);

      const summary = await screen.findByRole("alert");
      expect(summary.textContent).toContain(errorText);
      await waitFor(() => {
        expect(document.activeElement).toBe(summary);
      });
      expect(createOnServer).not.toHaveBeenCalled();
    },
  );

  it("test_name_with_100_characters_is_sent", async () => {
    renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    // An emoji is one character, like on the server.
    const longestName = `${"x".repeat(99)}😀`;
    await createToken(longestName);
    expect(createOnServer.mock.calls[0][0].body.partner_name).toBe(longestName);
  });

  it("test_several_clicks_in_one_moment_send_one_request", async () => {
    renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    changeField(texts.partnerLabel, "Invented partner 9");
    const form = screen.getByRole("form", { name: texts.createTitle });
    // All in one batch, so no new render comes between them.
    act(() => {
      fireEvent.submit(form);
      fireEvent.submit(form);
      fireEvent.submit(form);
    });
    await screen.findByRole("dialog", { name: texts.tokenDialogTitle });
    expect(createOnServer).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["/partner_name", "too_long", englishMessages.fieldErrors.too_long],
    ["/partner_name", "invalid", englishMessages.fieldErrors.invalid_format],
    ["/expires_at", "out_of_range", texts.lastDayRangeText],
  ])(
    "test_server_error_at_%s_%s_shows_at_the_field",
    async (pointer, code, errorText) => {
      createOnServer.mockRejectedValue(
        new ApiError({
          status: 422,
          code: "validation_failed",
          title: "Request failed",
          detail: null,
          instance: "/api/v1/admin/mcp-access-tokens",
          fieldErrors: [{ pointer, code, detail: "Invented detail" }],
        }),
      );
      renderAdminListView(<AdminMcpTokensView />);
      await findAdminListCard("Invented partner 1");
      changeField(texts.partnerLabel, "Invented partner 9");
      pressButton(texts.createButton);

      const summary = await screen.findByRole("alert");
      expect(summary.textContent).toContain(errorText);
      expect(summary.textContent).not.toContain(texts.createErrorTitle);
      // A new text takes the error of the server away.
      const label =
        pointer === "/partner_name" ? texts.partnerLabel : texts.lastDayLabel;
      changeField(label, "31.12.2027");
      expect(screen.queryByRole("alert")).toBeNull();
    },
  );

  it("test_clear_refusal_shows_a_normal_error", async () => {
    createOnServer.mockRejectedValue(buildApiError(429, "rate_limited"));
    renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    changeField(texts.partnerLabel, "Invented partner 9");
    pressButton(texts.createButton);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(texts.createErrorTitle);
    expect(alert.textContent).not.toContain(texts.lostAnswerTitle);
    expect(countListRequests()).toBe(1);
    // The typed name stays for the next try.
    expect(
      screen.getByLabelText<HTMLInputElement>(texts.partnerLabel).value,
    ).toBe("Invented partner 9");
  });
});

describe("AdminMcpTokensView: lost answer", () => {
  it.each([
    ["network_error", () => buildApiError(0, "network_error")],
    ["server_error", () => buildApiError(500, "internal_error")],
    ["unreadable_answer", () => buildApiError(201, "unexpected_response")],
    ["cut_answer", () => new TypeError("The invented body was cut.")],
  ])("test_%s_says_that_a_token_may_exist", async (_name, buildError) => {
    // Arrange: the server created the token, but the answer never came.
    createOnServer.mockImplementation(async () => {
      serverTokens = [
        buildMcpAccessToken(9, { partner_name: "Unseen partner" }),
        ...serverTokens,
      ];
      throw buildError();
    });
    renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");

    // Act
    changeField(texts.partnerLabel, "Unseen partner");
    pressButton(texts.createButton);

    // Assert: the text, the new list, and no second request by itself.
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(texts.lostAnswerTitle);
    expect(alert.textContent).toContain(texts.lostAnswerText);
    await findAdminListCard("Unseen partner");
    expect(createOnServer).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("test_no_answer_after_30_seconds_counts_as_lost", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    createOnServer.mockImplementation(
      ({ signal }: RequestOptions) =>
        new Promise((_resolve, reject) => {
          signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        }),
    );
    renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    changeField(texts.partnerLabel, "Invented partner 9");
    pressButton(texts.createButton);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(29_000);
    });
    expect(screen.queryByText(texts.lostAnswerTitle)).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    expect(screen.queryByText(texts.lostAnswerTitle)).not.toBeNull();
    expect(createOnServer).toHaveBeenCalledTimes(1);
  });
});

describe("AdminMcpTokensView: secret", () => {
  it("test_open_dialog_shows_the_token_in_a_safe_field_only", async () => {
    const queryClient = renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    const dialog = await createToken();
    const tokenField = within(dialog).getByRole<HTMLInputElement>("textbox");
    expect(tokenField.value).toBe(inventedFullToken);
    expect(tokenField.readOnly).toBe(true);
    expect(tokenField.getAttribute("translate")).toBe("no");
    expect(tokenField.getAttribute("spellcheck")).toBe("false");
    expect(tokenField.getAttribute("autocomplete")).toBe("off");
    expect(tokenField.hasAttribute("name")).toBe(false);

    // It is on the page once, and nowhere else, also not in the two caches.
    expect(
      document.documentElement.outerHTML.split(inventedFullToken),
    ).toHaveLength(2);
    expect(readHiddenPlaces(queryClient)).not.toContain(inventedFullToken);
  });

  it("test_dialog_closes_only_after_the_check_mark", async () => {
    const queryClient = renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    const dialog = await createToken();

    // Before the check mark nothing closes it.
    fireEvent.keyDown(dialog, { key: "Escape" });
    fireEvent.click(within(dialog).getByRole("button", { name: texts.closeButton }));
    await act(async () => {});
    expect(screen.queryByRole("dialog")).not.toBeNull();

    fireEvent.click(
      within(dialog).getByRole("checkbox", { name: texts.copiedCheckboxLabel }),
    );
    fireEvent.click(within(dialog).getByRole("button", { name: texts.closeButton }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(readEveryPlace(queryClient)).not.toContain(inventedFullToken);
    await waitFor(() => {
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: texts.createButton }),
      );
    });
    // The empty form shows no error, and the status line names the partner.
    expect(screen.queryByText(englishMessages.fieldErrors.required)).toBeNull();
    screen.getByText("The token for “Invented partner 9” was created.");
  });

  it("test_escape_closes_after_the_check_mark", async () => {
    renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    const dialog = await createToken();
    fireEvent.click(within(dialog).getByRole("checkbox"));
    fireEvent.keyDown(dialog, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });

  it("test_token_is_gone_when_the_browser_leaves_the_page", async () => {
    const queryClient = renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    await createToken();
    fireEvent(window, new Event("pagehide"));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(readEveryPlace(queryClient)).not.toContain(inventedFullToken);
  });

  it("test_token_is_gone_when_another_page_opens_in_the_app", async () => {
    const { queryClient, setPageMode } = renderPageToLeave();
    await createToken();
    expect(readEveryPlace(queryClient)).toContain(inventedFullToken);

    setPageMode("hidden");

    expect(readEveryPlace(queryClient)).not.toContain(inventedFullToken);
    setPageMode("visible");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("test_answer_after_leaving_shows_no_token_but_says_it_may_exist", async () => {
    let sendAnswer: () => void = () => {};
    const answer = { ...buildMcpAccessToken(9), token: inventedFullToken };
    createOnServer.mockReturnValue(
      new Promise((resolve) => {
        sendAnswer = () => resolve(answer);
      }),
    );
    const { queryClient, setPageMode } = renderPageToLeave();
    changeField(texts.partnerLabel, "Invented partner 9");
    pressButton(texts.createButton);
    await waitFor(() => expect(createOnServer).toHaveBeenCalled());

    setPageMode("hidden");
    await act(async () => sendAnswer());

    expect(readEveryPlace(queryClient)).not.toContain(inventedFullToken);
    setPageMode("visible");
    await waitFor(() => {
      expect(screen.queryByText(texts.lostAnswerTitle)).not.toBeNull();
    });
    expect(readEveryPlace(queryClient)).not.toContain(inventedFullToken);
  });

  it("test_copy_button_copies_the_token_and_says_so", async () => {
    const writeText = vi.fn(async () => {});
    setClipboard({ writeText });
    renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    const dialog = await createToken();
    fireEvent.click(within(dialog).getByRole("button", { name: texts.copyButton }));
    await waitFor(() => {
      expect(within(dialog).getByRole("status").textContent).toBe(
        texts.copiedText,
      );
    });
    expect(writeText).toHaveBeenCalledExactlyOnceWith(inventedFullToken);
  });

  it.each([
    ["refuses", { writeText: () => Promise.reject(new Error("Not allowed")) }],
    ["has_no_clipboard", undefined],
  ])("test_token_is_selected_when_the_browser_%s", async (_name, clipboard) => {
    setClipboard(clipboard);
    renderAdminListView(<AdminMcpTokensView />);
    await findAdminListCard("Invented partner 1");
    const dialog = await createToken();
    fireEvent.click(within(dialog).getByRole("button", { name: texts.copyButton }));
    const alert = await within(dialog).findByRole("alert");
    expect(alert.textContent).toBe(texts.copyRefusedText);
    const tokenField = within(dialog).getByRole<HTMLInputElement>("textbox");
    expect(document.activeElement).toBe(tokenField);
    expect(tokenField.selectionStart).toBe(0);
    expect(tokenField.selectionEnd).toBe(inventedFullToken.length);
  });
});

describe("AdminMcpTokensView: revoke", () => {
  /** Open the question for the first token. */
  async function askToRevoke() {
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Revoke: Invented partner 1, prefix-1",
      }),
    );
    return screen.findByRole("alertdialog", { name: texts.revokeDialogTitle });
  }

  it("test_expired_token_is_revoked_after_the_question", async () => {
    serverTokens = [buildMcpAccessToken(1, { is_valid: false })];
    renderAdminListView(<AdminMcpTokensView />);
    const dialog = await askToRevoke();
    expect(dialog.textContent).toContain("Invented partner 1");
    expect(dialog.textContent).toContain("prefix-1");
    expect(dialog.textContent).toContain("cannot be taken back");
    expect(revokeOnServer).not.toHaveBeenCalled();

    fireEvent.click(
      within(dialog).getByRole("button", { name: texts.revokeConfirmButton }),
    );
    await screen.findByText("The token of “Invented partner 1” was revoked.");
    const card = await findAdminListCard("Invented partner 1");
    expect(getAdminListValues(card)[0]).toBe(texts.statusRevoked);
    await waitFor(() => {
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { level: 1 }),
      );
    });
  });

  it("test_cancel_sends_nothing_and_gives_the_focus_back", async () => {
    renderAdminListView(<AdminMcpTokensView />);
    const dialog = await askToRevoke();
    fireEvent.click(
      within(dialog).getByRole("button", { name: texts.cancelButton }),
    );
    await waitFor(() => {
      expect(document.activeElement).toBe(
        screen.getByRole("button", {
          name: "Revoke: Invented partner 1, prefix-1",
        }),
      );
    });
    expect(revokeOnServer).not.toHaveBeenCalled();
  });

  it("test_conflict_says_already_revoked_and_loads_the_list_again", async () => {
    revokeOnServer.mockImplementation(async () => {
      serverTokens = [
        buildMcpAccessToken(1, {
          is_valid: false,
          revoked_at: "2026-12-28T10:00:00Z",
        }),
      ];
      throw buildApiError(409, "invalid_state");
    });
    renderAdminListView(<AdminMcpTokensView />);
    const dialog = await askToRevoke();
    fireEvent.click(
      within(dialog).getByRole("button", { name: texts.revokeConfirmButton }),
    );
    await screen.findByText(/was already revoked/);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    const card = await findAdminListCard("Invented partner 1");
    expect(getAdminListValues(card)[0]).toBe(texts.statusRevoked);
  });

  it("test_error_stays_in_the_question_and_loads_the_list_again", async () => {
    revokeOnServer.mockRejectedValue(buildApiError(500, "internal_error"));
    renderAdminListView(<AdminMcpTokensView />);
    const dialog = await askToRevoke();
    fireEvent.click(
      within(dialog).getByRole("button", { name: texts.revokeConfirmButton }),
    );
    const alert = await within(dialog).findByRole("alert");
    expect(alert.textContent).toContain(texts.revokeErrorTitle);
    await waitFor(() => {
      expect(countListRequests()).toBe(2);
    });
  });
});
