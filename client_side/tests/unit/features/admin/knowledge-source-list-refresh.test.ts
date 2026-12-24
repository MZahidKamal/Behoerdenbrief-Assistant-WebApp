/**
 * Unit tests for the reload of the lists after a change of a knowledge source
 * (SCREENS S-18, MEMORY D-326). AdminRouteGuard shows the page only while the
 * authority list query is a success, so a failed reload must not touch it.
 */
import { QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { adminAuthorityListQueryKey } from "@/features/admin/hooks/useAdminAccessCheck";
import {
  reactToKnowledgeSourceError,
  refreshKnowledgeSourceLists,
} from "@/features/admin/knowledge-source-list-refresh";
import { buildAdminAuthority } from "@/tests/support/admin-authority";
import { buildApiError } from "@/tests/support/api-error";

// The mocks are created before vi.mock runs, so the factories can use them.
const fakeApiClient = vi.hoisted(() => ({ requestApi: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

const getAccessToken = async () => "invented-access-token";
const oldList = { items: [buildAdminAuthority()] };
const newList = { items: [buildAdminAuthority({ knowledge_source_count: 1 })] };

/** Run the reload and wait until the authority request is answered. */
async function refreshAndWait(queryClient: QueryClient) {
  await refreshKnowledgeSourceLists(queryClient, getAccessToken);
  await vi.waitFor(() => {
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
  });
  await new Promise((resolve) => setTimeout(resolve, 0));
}

let queryClient: QueryClient;

beforeEach(() => {
  queryClient = new QueryClient();
  queryClient.setQueryData(adminAuthorityListQueryKey, oldList);
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockResolvedValue(newList);
});

describe("refreshKnowledgeSourceLists", () => {
  it("test_refresh_puts_the_new_authority_list_into_the_cache", async () => {
    await refreshAndWait(queryClient);
    expect(queryClient.getQueryData(adminAuthorityListQueryKey)).toEqual(newList);
  });

  it("test_failed_refresh_keeps_the_access_check_a_success", async () => {
    fakeApiClient.requestApi.mockRejectedValue(
      buildApiError(503, "service_unavailable"),
    );
    await refreshAndWait(queryClient);
    const queryState = queryClient.getQueryState(adminAuthorityListQueryKey);
    expect(queryState?.status).toBe("success");
    expect(queryState?.data).toEqual(oldList);
    expect(queryState?.isInvalidated).toBe(false);
  });

  it("test_403_of_the_refresh_checks_the_access_again", async () => {
    fakeApiClient.requestApi.mockRejectedValue(buildApiError(403, "forbidden"));
    await refreshAndWait(queryClient);
    expect(
      queryClient.getQueryState(adminAuthorityListQueryKey)?.isInvalidated,
    ).toBe(true);
  });

  it("test_refresh_after_a_logout_leaves_the_cache_empty", async () => {
    queryClient.clear();
    await refreshAndWait(queryClient);
    expect(
      queryClient.getQueryData(adminAuthorityListQueryKey),
    ).toBeUndefined();
  });
});

describe("reactToKnowledgeSourceError", () => {
  it.each([
    [404, "not_found", 1],
    [409, "invalid_state", 0],
  ])("test_status_%i_%s_reloads_the_lists_%i_times", async (status, code, count) => {
    reactToKnowledgeSourceError(
      queryClient,
      getAccessToken,
      buildApiError(status, code),
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(count);
  });
});
