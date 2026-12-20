/**
 * Hook tests for adding and changing an authority (SCREENS S-17;
 * API_DESIGN §5.2): the request, and the new load of the list after a save
 * or a refused save. The API client and the login status are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  recheckAdminAccessAfterRefusal,
  refreshAdminAuthorityList,
} from "@/features/admin/admin-authority-list-refresh";
import { useChangeAuthority } from "@/features/admin/hooks/useChangeAuthority";
import { useCreateAuthority } from "@/features/admin/hooks/useCreateAuthority";
import { adminAuthorityListQueryKey } from "@/features/admin/hooks/useAdminAccessCheck";
import { buildAdminAuthority } from "@/tests/support/admin-authority";
import { buildApiError } from "@/tests/support/api-error";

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

/**
 * Give a query client without retries and a wrapper for renderHook.
 *
 * @returns The query client and the wrapper component.
 */
function buildWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
  }
  return { queryClient, Wrapper };
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
});

describe("useCreateAuthority", () => {
  it("test_create_sends_post_with_token_and_body", async () => {
    // Arrange
    const createdAuthority = buildAdminAuthority();
    fakeApiClient.requestApi.mockResolvedValue(createdAuthority);
    const { Wrapper } = buildWrapper();
    const { result } = renderHook(() => useCreateAuthority(), {
      wrapper: Wrapper,
    });
    const requestBody = {
      display_name: "Jobcenter",
      description: null,
      alternative_names: [],
      is_active: true,
    };

    // Act
    let savedAuthority: unknown;
    await act(async () => {
      savedAuthority = await result.current.mutateAsync(requestBody);
    });

    // Assert
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith(
      "/api/v1/admin/authorities",
      { method: "POST", accessToken: "invented-access-token", body: requestBody },
    );
    expect(savedAuthority).toEqual(createdAuthority);
  });

  it("test_create_loads_the_list_again_after_success", async () => {
    // Arrange
    fakeApiClient.requestApi.mockResolvedValue(buildAdminAuthority());
    const { queryClient, Wrapper } = buildWrapper();
    const invalidateQueries = vi.spyOn(queryClient, "invalidateQueries");
    const { result } = renderHook(() => useCreateAuthority(), {
      wrapper: Wrapper,
    });

    // Act
    await act(async () => {
      await result.current.mutateAsync({
        display_name: "Jobcenter",
        is_active: false,
      });
    });

    // Assert
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: adminAuthorityListQueryKey,
    });
  });

  it("test_create_checks_admin_access_again_after_403", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(buildApiError(403, "mfa_required"));
    const { queryClient, Wrapper } = buildWrapper();
    const invalidateQueries = vi.spyOn(queryClient, "invalidateQueries");
    const { result } = renderHook(() => useCreateAuthority(), {
      wrapper: Wrapper,
    });

    // Act
    act(() => {
      result.current.mutate({ display_name: "Jobcenter", is_active: false });
    });

    // Assert
    await waitFor(() => {
      expect(result.current.isError).toBe(true);
    });
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: adminAuthorityListQueryKey,
    });
  });

  it("test_create_keeps_the_list_after_a_name_conflict", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildApiError(409, "authority_name_exists"),
    );
    const { queryClient, Wrapper } = buildWrapper();
    const invalidateQueries = vi.spyOn(queryClient, "invalidateQueries");
    const { result } = renderHook(() => useCreateAuthority(), {
      wrapper: Wrapper,
    });

    // Act
    act(() => {
      result.current.mutate({ display_name: "Jobcenter", is_active: false });
    });

    // Assert
    await waitFor(() => {
      expect(result.current.isError).toBe(true);
    });
    expect(invalidateQueries).not.toHaveBeenCalled();
  });
});

describe("useChangeAuthority", () => {
  it("test_change_sends_patch_with_path_parameter_and_body", async () => {
    // Arrange
    const changedAuthority = buildAdminAuthority({ is_active: false });
    fakeApiClient.requestApi.mockResolvedValue(changedAuthority);
    const { Wrapper } = buildWrapper();
    const { result } = renderHook(() => useChangeAuthority(), {
      wrapper: Wrapper,
    });

    // Act
    let savedAuthority: unknown;
    await act(async () => {
      savedAuthority = await result.current.mutateAsync({
        authorityId: "9a1b-0001",
        changes: { is_active: false },
      });
    });

    // Assert
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith(
      "/api/v1/admin/authorities/{authority_id}",
      {
        method: "PATCH",
        accessToken: "invented-access-token",
        pathParameters: { authority_id: "9a1b-0001" },
        body: { is_active: false },
      },
    );
    expect(savedAuthority).toEqual(changedAuthority);
  });

  it("test_change_loads_the_list_again_after_success", async () => {
    // Arrange
    fakeApiClient.requestApi.mockResolvedValue(buildAdminAuthority());
    const { queryClient, Wrapper } = buildWrapper();
    const invalidateQueries = vi.spyOn(queryClient, "invalidateQueries");
    const { result } = renderHook(() => useChangeAuthority(), {
      wrapper: Wrapper,
    });

    // Act
    await act(async () => {
      await result.current.mutateAsync({ authorityId: "x", changes: {} });
    });

    // Assert
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: adminAuthorityListQueryKey,
    });
  });

  it("test_change_checks_admin_access_again_after_session_expired", async () => {
    // Arrange
    fakeApiClient.requestApi.mockRejectedValue(
      buildApiError(403, "admin_session_expired"),
    );
    const { queryClient, Wrapper } = buildWrapper();
    const invalidateQueries = vi.spyOn(queryClient, "invalidateQueries");
    const { result } = renderHook(() => useChangeAuthority(), {
      wrapper: Wrapper,
    });

    // Act
    act(() => {
      result.current.mutate({ authorityId: "x", changes: {} });
    });

    // Assert
    await waitFor(() => {
      expect(result.current.isError).toBe(true);
    });
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: adminAuthorityListQueryKey,
    });
  });
});

describe("admin authority list refresh", () => {
  it("test_recheck_ignores_an_error_that_is_not_a_403", () => {
    // Arrange
    const { queryClient } = buildWrapper();
    const invalidateQueries = vi.spyOn(queryClient, "invalidateQueries");

    // Act
    recheckAdminAccessAfterRefusal(queryClient, buildApiError(500, "internal_error"));
    recheckAdminAccessAfterRefusal(queryClient, new TypeError("broken"));

    // Assert
    expect(invalidateQueries).not.toHaveBeenCalled();
  });

  it("test_refresh_marks_the_list_query_as_old", async () => {
    // Arrange
    const { queryClient } = buildWrapper();
    queryClient.setQueryData(adminAuthorityListQueryKey, { items: [] });

    // Act
    await refreshAdminAuthorityList(queryClient);

    // Assert
    expect(
      queryClient.getQueryState(adminAuthorityListQueryKey)?.isInvalidated,
    ).toBe(true);
  });
});
