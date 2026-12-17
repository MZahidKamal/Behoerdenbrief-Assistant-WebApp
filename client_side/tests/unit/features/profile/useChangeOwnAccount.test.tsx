/**
 * Unit tests for the hook that changes the own account with
 * `PATCH /api/v1/me` (API_DESIGN §4.3; MEMORY D-238, D-240). The API
 * client and the login status are fakes; the query client is real.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  useChangeOwnAccount,
  type OwnAccountChangeRequest,
} from "@/features/profile/hooks/useChangeOwnAccount";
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
    getAccessToken: async () => testAccessToken,
  }),
}));

// An invented access token.
const testAccessToken = "invented-access-token";

// A change of the city, and the answer of the save.
const ownAccountChangeRequest: OwnAccountChangeRequest = {
  address_line: "Musterstraße 1",
  postal_code: "60311",
  city: "Offenbach am Main",
};
const changedAccount: OwnAccount = {
  ...buildOwnAccountWithAddress(),
  address: {
    address_line: "Musterstraße 1",
    postal_code: "60311",
    city: "Offenbach am Main",
  },
};

/**
 * Run the hook inside a new query client.
 *
 * @returns The renderHook result and the query client.
 */
function renderChangeOwnAccountHook() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  function QueryTestProvider({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
  }
  const hookResult = renderHook(() => useChangeOwnAccount(), {
    wrapper: QueryTestProvider,
  });
  return { result: hookResult.result, queryClient };
}

describe("useChangeOwnAccount", () => {
  beforeEach(() => {
    fakeApiClient.requestApi.mockReset();
    fakeApiClient.requestApi.mockResolvedValue(changedAccount);
  });

  it("test_change_own_account_sends_patch_with_body_and_token", async () => {
    // Arrange
    const { result } = renderChangeOwnAccountHook();

    // Act
    act(() => {
      result.current.mutate(ownAccountChangeRequest);
    });

    // Assert
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith("/api/v1/me", {
      method: "PATCH",
      accessToken: testAccessToken,
      body: ownAccountChangeRequest,
    });
  });

  it("test_change_own_account_writes_answer_into_own_account_cache", async () => {
    // Arrange
    const { result, queryClient } = renderChangeOwnAccountHook();
    queryClient.setQueryData(ownAccountQueryKey, buildOwnAccountWithAddress());

    // Act
    act(() => {
      result.current.mutate(ownAccountChangeRequest);
    });

    // Assert
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(queryClient.getQueryData(ownAccountQueryKey)).toEqual(changedAccount);
  });

  it("test_change_own_account_cancels_a_running_own_account_query", async () => {
    // Arrange: a `GET /me` that never answers is running.
    const { result, queryClient } = renderChangeOwnAccountHook();
    void queryClient.prefetchQuery({
      queryKey: ownAccountQueryKey,
      queryFn: () => new Promise<OwnAccount>(() => {}),
    });
    expect(queryClient.getQueryState(ownAccountQueryKey)?.fetchStatus).toBe(
      "fetching",
    );

    // Act
    act(() => {
      result.current.mutate(ownAccountChangeRequest);
    });

    // Assert: the old request was stopped before the save.
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(queryClient.getQueryState(ownAccountQueryKey)?.fetchStatus).toBe(
      "idle",
    );
  });
});
