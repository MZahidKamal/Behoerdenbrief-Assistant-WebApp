/**
 * Hook tests for reading the own account (API_DESIGN §4.3): after a
 * successful `GET /me` Sentry gets the account id, and nothing after a
 * failed one (SECURITY §15). The API client, the login status and the
 * Sentry user are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { buildApiError } from "@/tests/support/api-error";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, setSentryUserIdMock } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  setSentryUserIdMock: vi.fn(),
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

vi.mock("@/lib/sentry/sentry-user", () => ({
  setSentryUserId: setSentryUserIdMock,
}));

/**
 * Give a wrapper with a query client without retries for renderHook.
 *
 * @returns The wrapper component.
 */
function buildWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
  }
  return Wrapper;
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  setSentryUserIdMock.mockReset();
});

describe("useOwnAccount", () => {
  it("test_own_account_sets_sentry_user_id_after_success", async () => {
    // Arrange
    const ownAccount = buildOwnAccount();
    fakeApiClient.requestApi.mockResolvedValue(ownAccount);

    // Act
    const { result } = renderHook(() => useOwnAccount(), {
      wrapper: buildWrapper(),
    });

    // Assert
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(result.current.data).toEqual(ownAccount);
    expect(setSentryUserIdMock).toHaveBeenCalledTimes(1);
    expect(setSentryUserIdMock).toHaveBeenCalledWith(ownAccount.id);
  });

  it("test_own_account_sets_no_sentry_user_id_after_failure", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildApiError(500, "internal_error"),
    );

    // Act
    const { result } = renderHook(() => useOwnAccount(), {
      wrapper: buildWrapper(),
    });

    // Assert
    await waitFor(() => {
      expect(result.current.isError).toBe(true);
    });
    expect(setSentryUserIdMock).not.toHaveBeenCalled();
  });
});
