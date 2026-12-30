/**
 * Hooks with the requests of the MCP access tokens page (SCREENS S-23; PRD
 * AD-14; API_DESIGN §5.9): the list, a new token, and the end of a token.
 *
 * The full token is a secret that the server gives only once. It goes from
 * the answer straight to a function of the page, and never into the cache of
 * TanStack Query: a mutation keeps what its function returns.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";

import { recheckAdminAccessAfterRefusal } from "@/features/admin/admin-authority-list-refresh";
import type { McpAccessTokenCreateRequest } from "@/features/admin/admin-list-types";
import { useAdminList } from "@/features/admin/hooks/useAdminList";
import { isAnswerLost } from "@/features/admin/mcp-access-token-rules";
import { requestApi } from "@/lib/api";
import { ApiError } from "@/lib/api/client";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { useOnPageLeave } from "@/lib/useClearSecretsOnLeave";

const listName = "mcp-access-tokens";

// The list has no filters; one object keeps its query key the same.
const noFilters = {};

// After this time without an answer the page stops waiting for a new token.
const createTimeoutMilliseconds = 30_000;

/** The answer to a new token was lost: the token may exist, unseen. */
export class LostTokenAnswerError extends Error {
  constructor() {
    super("The answer to the new token was lost.");
    this.name = "LostTokenAnswerError";
  }
}

/**
 * Give the list of the tokens, the newest first.
 *
 * @returns The list of useAdminList with two more functions: `reloadTokens`
 *   loads the shown page again, and `showNewestTokens` loads page 1.
 */
export function useMcpAccessTokenList() {
  const queryClient = useQueryClient();
  const list = useAdminList({
    listName,
    initialFilters: noFilters,
    requestPage: ({ page, accessToken, signal }) =>
      requestApi("/api/v1/admin/mcp-access-tokens", {
        method: "GET",
        accessToken,
        queryParameters: { page },
        signal,
      }),
  });

  /** Load the shown page again. */
  async function reloadTokens(): Promise<void> {
    // A request that started before the change could still bring the old list.
    await queryClient.cancelQueries({ queryKey: ["admin", "lists", listName] });
    await list.query.refetch();
  }

  /** Load page 1, where a new token stands. */
  async function showNewestTokens(): Promise<void> {
    if (list.page === 1) {
      await reloadTokens();
    } else {
      list.changePage(1);
    }
  }

  return { ...list, reloadTokens, showNewestTokens };
}

/**
 * Give the mutation that creates a token. It is never sent again by itself,
 * because a second request would create a second token.
 *
 * @param showToken - Gets the full token once. Only the open dialog keeps it.
 * @returns The mutation. It has no result. Its error is a
 *   {@link LostTokenAnswerError} when a token may exist that nobody has seen.
 */
export function useCreateMcpAccessToken(
  showToken: (token: string, partnerName: string) => void,
) {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  const leaveCountRef = useRef(0);
  useOnPageLeave(() => {
    leaveCountRef.current += 1;
  });
  return useMutation({
    retry: false,
    mutationFn: async (request: McpAccessTokenCreateRequest): Promise<void> => {
      const leaveCountAtStart = leaveCountRef.current;
      // An error here comes before the request, so no answer is lost.
      const accessToken = await getAccessToken();
      const abortController = new AbortController();
      const timeoutId = setTimeout(() => {
        abortController.abort();
      }, createTimeoutMilliseconds);
      try {
        const createdToken = await requestApi(
          "/api/v1/admin/mcp-access-tokens",
          {
            method: "POST",
            accessToken,
            body: request,
            signal: abortController.signal,
          },
        );
        // The user left the page before the answer: nobody sees the token.
        if (leaveCountRef.current !== leaveCountAtStart) {
          throw new LostTokenAnswerError();
        }
        showToken(createdToken.token, createdToken.partner_name);
      } catch (error) {
        throw isAnswerLost(error) ? new LostTokenAnswerError() : error;
      } finally {
        clearTimeout(timeoutId);
      }
    },
    onError: (error) => {
      recheckAdminAccessAfterRefusal(queryClient, error);
    },
  });
}

/** How a revoke ended; `alreadyRevoked` means that somebody was faster. */
export type RevokeEnd = "revoked" | "alreadyRevoked";

/**
 * Give the mutation that ends a token for ever, by its id.
 *
 * @returns The mutation. A `409 invalid_state` is an end and not an error.
 */
export function useRevokeMcpAccessToken() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  return useMutation({
    retry: false,
    mutationFn: async (tokenId: string): Promise<RevokeEnd> => {
      try {
        await requestApi(
          "/api/v1/admin/mcp-access-tokens/{mcp_access_token_id}/revoke",
          {
            method: "POST",
            accessToken: await getAccessToken(),
            pathParameters: { mcp_access_token_id: tokenId },
          },
        );
        return "revoked";
      } catch (error) {
        if (error instanceof ApiError && error.code === "invalid_state") {
          return "alreadyRevoked";
        }
        throw error;
      }
    },
    onError: (error) => {
      recheckAdminAccessAfterRefusal(queryClient, error);
    },
  });
}
