/**
 * Unit tests for the hook that saves the reminder settings with
 * `PATCH /api/v1/me/notification-settings` (API_DESIGN §4.3). The API client
 * and the login status are fakes; the query client is real.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useChangeNotificationSettings } from "@/features/notifications/hooks/useChangeNotificationSettings";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import { buildOwnAccountWithAddress } from "@/tests/support/own-account";

// The mocked typed request. vi.hoisted makes it exist before the
// vi.mock factory runs.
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

const oldAccount = buildOwnAccountWithAddress();
const savedSettings: OwnAccount["notification_settings"] = {
  ...oldAccount.notification_settings,
  reminder_email_enabled:
    !oldAccount.notification_settings.reminder_email_enabled,
};

/**
 * Run the hook inside a new query client.
 *
 * @returns The renderHook result and the query client.
 */
function renderChangeNotificationSettingsHook() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  function QueryTestProvider({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
  }
  const hookResult = renderHook(() => useChangeNotificationSettings(), {
    wrapper: QueryTestProvider,
  });
  return { result: hookResult.result, queryClient };
}

describe("useChangeNotificationSettings", () => {
  beforeEach(() => {
    fakeApiClient.requestApi.mockReset();
    fakeApiClient.requestApi.mockResolvedValue(savedSettings);
  });

  it("test_save_settings_is_not_undone_by_an_older_slow_request", async () => {
    // Arrange: a `GET /me` with the old settings started before the save.
    const { result, queryClient } = renderChangeNotificationSettingsHook();
    queryClient.setQueryData(ownAccountQueryKey, oldAccount);
    let answerOldRequest: (account: OwnAccount) => void = () => {};
    const oldRequest = queryClient.prefetchQuery({
      queryKey: ownAccountQueryKey,
      queryFn: () =>
        new Promise<OwnAccount>((resolve) => {
          answerOldRequest = resolve;
        }),
    });
    expect(queryClient.getQueryState(ownAccountQueryKey)?.fetchStatus).toBe(
      "fetching",
    );

    // Act: the save ends first, and then the old answer arrives.
    act(() => {
      result.current.mutate({
        reminder_email_enabled: savedSettings.reminder_email_enabled,
      });
    });
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    await act(async () => {
      answerOldRequest(oldAccount);
      await oldRequest;
    });

    // Assert
    expect(queryClient.getQueryData(ownAccountQueryKey)).toEqual({
      ...oldAccount,
      notification_settings: savedSettings,
    });
  });

  it("test_save_settings_brings_no_account_back_after_a_logout", async () => {
    // Arrange: the cache is empty.
    const { result, queryClient } = renderChangeNotificationSettingsHook();

    // Act
    act(() => {
      result.current.mutate({ reminder_email_enabled: true });
    });

    // Assert
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(queryClient.getQueryData(ownAccountQueryKey)).toBeUndefined();
  });
});
