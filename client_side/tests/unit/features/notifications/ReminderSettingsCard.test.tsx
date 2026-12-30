/**
 * Component tests for the reminder settings form (SCREENS S-14; PRD N-01 to
 * N-04; MEMORY D-354): only changes are sent, and no stored day gets lost.
 */
import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ReminderSettingsCard } from "@/features/notifications/components/ReminderSettingsCard";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import { createQueryClient } from "@/lib/query-client";
import englishMessages from "@/messages/en.json";
import { buildApiError } from "@/tests/support/api-error";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mock is created before vi.mock runs, so the factory can use it.
const fakeApiClient = vi.hoisted(() => ({ requestApi: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: { id: "6b0d2f9e-1c55-4a8e-9a43-0e2b7a1d5c10" },
    getAccessToken: async () => "invented-access-token",
  }),
}));

const texts = englishMessages.reminderSettings;

type Settings = OwnAccount["notification_settings"];

// The account of the fake server.
let serverAccount: OwnAccount = buildOwnAccount();
const saveOnServer = vi.fn();

/** Set the stored days of the fake server. */
function storeDays(days: number[], changedFields: Partial<OwnAccount> = {}) {
  serverAccount = {
    ...buildOwnAccount(),
    ...changedFields,
    notification_settings: {
      reminder_email_enabled: true,
      reminder_push_enabled: false,
      reminder_days_before_deadline: days,
    },
  };
}

/** Render the card and wait for the form. */
async function renderCard(): Promise<QueryClient> {
  const queryClient = createQueryClient();
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <ReminderSettingsCard />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  await screen.findByRole("button", { name: texts.saveButton });
  return queryClient;
}

/** Give a checkbox by its label. */
function getCheckbox(name: string): HTMLElement {
  return screen.getByRole("checkbox", { name });
}

/** Give the field for the other days. */
function getOtherDaysField(): HTMLInputElement {
  return screen.getByLabelText<HTMLInputElement>(texts.otherDaysLabel);
}

/** Press "Save". */
function pressSave() {
  fireEvent.click(screen.getByRole("button", { name: texts.saveButton }));
}

/** Give the shown values: email, 7, 3 and 1 day, and the other days. */
function getShownValues() {
  return [
    ...[
      texts.emailLabel,
      "7 days before",
      "3 days before",
      "1 day before",
    ].map((name) => getCheckbox(name).getAttribute("aria-checked")),
    getOtherDaysField().value,
  ];
}

beforeEach(() => {
  storeDays([7, 3, 1]);
  saveOnServer.mockReset();
  saveOnServer.mockImplementation(async (changes: Partial<Settings>) => {
    const newSettings = { ...serverAccount.notification_settings, ...changes };
    serverAccount = { ...serverAccount, notification_settings: newSettings };
    return newSettings;
  });
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(
    async (_path: string, options: { method?: string; body?: Partial<Settings> }) =>
      options.method === "PATCH" ? saveOnServer(options.body) : serverAccount,
  );
});

describe("ReminderSettingsCard: values", () => {
  it("test_every_stored_day_shows", async () => {
    storeDays([30, 14, 7, 1]);
    await renderCard();
    expect(getShownValues()).toEqual(["true", "true", "false", "true", "30, 14"]);
  });

  it("test_page_says_that_a_reminder_has_no_letter_details", async () => {
    await renderCard();
    expect(screen.queryByText(texts.privacyText)).not.toBeNull();
  });

  it("test_push_checkbox_saves_only_the_account_and_never_asks", async () => {
    const requestPermission = vi.fn();
    vi.stubGlobal("Notification", { permission: "default", requestPermission });
    await renderCard();
    fireEvent.click(getCheckbox(texts.pushLabel));
    // Like the email, it is saved with the "Save" button only.
    expect(saveOnServer).not.toHaveBeenCalled();
    pressSave();
    await screen.findByText(texts.savedText);
    expect(saveOnServer).toHaveBeenCalledExactlyOnceWith({
      reminder_push_enabled: true,
    });
    expect(getCheckbox(texts.pushLabel).getAttribute("aria-checked")).toBe(
      "true",
    );
    expect(requestPermission).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("test_days_can_be_changed_while_email_is_off", async () => {
    await renderCard();
    fireEvent.click(getCheckbox(texts.emailLabel));
    fireEvent.click(getCheckbox("3 days before"));
    pressSave();
    await screen.findByText(texts.savedText);
    expect(saveOnServer).toHaveBeenCalledExactlyOnceWith({
      reminder_email_enabled: false,
      reminder_days_before_deadline: [7, 1],
    });
  });

  it("test_read_only_account_can_save", async () => {
    storeDays([7], { is_read_only: true });
    await renderCard();
    fireEvent.click(getCheckbox("1 day before"));
    pressSave();
    await screen.findByText(texts.savedText);
  });
});

describe("ReminderSettingsCard: save", () => {
  it("test_changed_email_sends_only_the_email", async () => {
    storeDays([45, 7]);
    await renderCard();
    fireEvent.click(getCheckbox(texts.emailLabel));
    pressSave();
    await screen.findByText(texts.savedText);
    expect(saveOnServer).toHaveBeenCalledExactlyOnceWith({
      reminder_email_enabled: false,
    });
  });

  it("test_changed_checkbox_keeps_the_other_stored_days", async () => {
    storeDays([45, 30, 7]);
    await renderCard();
    fireEvent.click(getCheckbox("7 days before"));
    fireEvent.click(getCheckbox("1 day before"));
    pressSave();
    await screen.findByText(texts.savedText);
    expect(saveOnServer).toHaveBeenCalledExactlyOnceWith({
      reminder_days_before_deadline: [45, 30, 1],
    });
  });

  it("test_bengali_and_double_days_are_sent_once_as_numbers", async () => {
    await renderCard();
    fireEvent.change(getOtherDaysField(), { target: { value: "১৪ 14, 7, ৩০" } });
    pressSave();
    await screen.findByText(texts.savedText);
    expect(saveOnServer).toHaveBeenCalledExactlyOnceWith({
      reminder_days_before_deadline: [30, 14, 7, 3, 1],
    });
    expect(getOtherDaysField().value).toBe("30, 14");
  });

  it("test_page_and_cache_show_the_values_of_the_answer", async () => {
    // Arrange: the server answers with other values than the sent ones.
    const answer: Settings = {
      reminder_email_enabled: false,
      reminder_push_enabled: false,
      reminder_days_before_deadline: [21, 3],
    };
    saveOnServer.mockResolvedValue(answer);
    const queryClient = await renderCard();

    // Act
    fireEvent.click(getCheckbox("7 days before"));
    pressSave();
    await screen.findByText(texts.savedText);

    // Assert
    expect(getShownValues()).toEqual(["false", "false", "true", "false", "21"]);
    expect(queryClient.getQueryData(ownAccountQueryKey)).toEqual({
      ...serverAccount,
      notification_settings: answer,
    });
  });

  it("test_old_account_answer_does_not_overwrite_the_saved_values", async () => {
    // Arrange: a reload of the account starts before the save and ends late.
    const queryClient = await renderCard();
    const oldAccount = serverAccount;
    let endReload: (account: OwnAccount) => void = () => {};
    fakeApiClient.requestApi.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          endReload = resolve;
        }),
    );
    void queryClient.invalidateQueries({ queryKey: ownAccountQueryKey });

    // Act
    fireEvent.click(getCheckbox("7 days before"));
    pressSave();
    await screen.findByText(texts.savedText);
    await act(async () => {
      endReload(oldAccount);
    });

    // Assert
    expect(getCheckbox("7 days before").getAttribute("aria-checked")).toBe(
      "false",
    );
  });

  it("test_nothing_changed_sends_nothing_and_says_so", async () => {
    storeDays([30, 7]);
    await renderCard();
    // Two clicks and another order give the stored values again.
    fireEvent.click(getCheckbox("7 days before"));
    fireEvent.click(getCheckbox("7 days before"));
    fireEvent.change(getOtherDaysField(), { target: { value: "৩০ 30" } });
    pressSave();
    await screen.findByText(texts.noChangesText);
    expect(saveOnServer).not.toHaveBeenCalled();
    expect(getOtherDaysField().value).toBe("30");
  });

  it("test_several_clicks_in_one_moment_send_one_request", async () => {
    await renderCard();
    fireEvent.click(getCheckbox("7 days before"));
    const form = screen.getByRole("form", { name: texts.title });
    act(() => {
      fireEvent.submit(form);
      fireEvent.submit(form);
    });
    await screen.findByText(texts.savedText);
    expect(saveOnServer).toHaveBeenCalledTimes(1);
  });

  it("test_refused_save_shows_the_error_and_keeps_the_changes", async () => {
    saveOnServer.mockRejectedValueOnce(buildApiError(500, "internal_error"));
    await renderCard();
    fireEvent.change(getOtherDaysField(), { target: { value: "14" } });
    pressSave();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(texts.saveErrorTitle);
    expect(getOtherDaysField().value).toBe("14");

    pressSave();
    await screen.findByText(texts.savedText);
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("ReminderSettingsCard: errors", () => {
  it.each(["0", "61", "2.5", "abc"])(
    "test_wrong_other_days_'%s'_show_an_error_and_send_nothing",
    async (text) => {
      await renderCard();
      fireEvent.change(getOtherDaysField(), { target: { value: text } });
      pressSave();
      const summary = await screen.findByRole("alert");
      expect(summary.textContent).toContain(texts.otherDaysErrorText);
      await waitFor(() => {
        expect(document.activeElement).toBe(summary);
      });
      expect(getOtherDaysField().getAttribute("aria-invalid")).toBe("true");
      expect(saveOnServer).not.toHaveBeenCalled();
    },
  );

  it("test_no_day_shows_how_to_turn_the_reminders_off", async () => {
    await renderCard();
    for (const name of ["7 days before", "3 days before", "1 day before"]) {
      fireEvent.click(getCheckbox(name));
    }
    pressSave();
    const summary = await screen.findByRole("alert");
    expect(summary.textContent).toContain(texts.noDayText);
    expect(texts.noDayText).toContain(texts.emailLabel);
    expect(texts.noDayText).toContain(texts.pushLabel);
    expect(saveOnServer).not.toHaveBeenCalled();

    // One day is enough to take the error away.
    fireEvent.click(getCheckbox("1 day before"));
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
