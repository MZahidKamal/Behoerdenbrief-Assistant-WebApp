/**
 * The mocked API of the MCP access tokens (API_DESIGN §5.9): the list, a new
 * token, and a revoke. The tokens are invented.
 */
import type { Page } from "@playwright/test";

import type {
  McpAccessToken,
  McpAccessTokenCreateRequest,
} from "@/features/admin/admin-list-types";
import { apiBaseUrl } from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";
import {
  buildAdminListPage,
  buildMcpAccessToken,
  inventedFullToken,
} from "@/tests/support/admin-lists";

const tokensPath = "/api/v1/admin/mcp-access-tokens";

/** What a test can do with the mocked tokens. */
export type MockMcpAccessTokens = {
  /** Give the body of every request that creates a token. */
  getCreateRequests: () => McpAccessTokenCreateRequest[];
  /** Give the number of list requests so far. */
  countListRequests: () => number;
  /** Create the next token, but cut the connection before the answer. */
  loseNextAnswer: () => void;
  /** Let another admin revoke every token, unseen by the open page. */
  revokeAllElsewhere: () => void;
};

/**
 * Answer the token endpoints like the API.
 *
 * @param page - The Playwright page.
 * @param firstTokens - The tokens at the start, the newest first.
 * @returns The controls of the mock.
 */
export async function mockMcpAccessTokens(
  page: Page,
  firstTokens: readonly McpAccessToken[],
): Promise<MockMcpAccessTokens> {
  let tokens = [...firstTokens];
  const createRequests: McpAccessTokenCreateRequest[] = [];
  let listRequestCount = 0;
  let isNextAnswerLost = false;

  /** Mark a token as revoked, like the server. */
  const markAsRevoked = (token: McpAccessToken): McpAccessToken => ({
    ...token,
    is_valid: false,
    revoked_at: token.revoked_at ?? "2026-12-29T09:00:00Z",
  });

  await page.route(
    (url) =>
      url.origin === new URL(apiBaseUrl).origin &&
      url.pathname.startsWith(tokensPath),
    async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (request.method() === "OPTIONS") {
        await fulfillJson(route, 204);
        return;
      }

      // The list.
      if (request.method() === "GET") {
        listRequestCount += 1;
        const pageNumber = Number(url.searchParams.get("page") ?? "1");
        await fulfillJson(route, 200, buildAdminListPage(tokens, pageNumber));
        return;
      }

      // A new token.
      if (url.pathname === tokensPath) {
        const body = request.postDataJSON() as McpAccessTokenCreateRequest;
        createRequests.push(body);
        const newToken = buildMcpAccessToken(900 + createRequests.length, {
          partner_name: body.partner_name,
          expires_at: body.expires_at ?? null,
        });
        tokens = [newToken, ...tokens];
        if (isNextAnswerLost) {
          isNextAnswerLost = false;
          await route.abort("connectionreset");
          return;
        }
        await fulfillJson(route, 201, { ...newToken, token: inventedFullToken });
        return;
      }

      // A revoke: `…/{id}/revoke`.
      const tokenId = url.pathname.split("/").at(-2);
      const token = tokens.find(({ id }) => id === tokenId);
      if (token === undefined || token.revoked_at !== null) {
        const status = token === undefined ? 404 : 409;
        await fulfillJson(route, status, {
          type: "about:blank",
          title: "Invented E2E error",
          status,
          detail: "Invented E2E error detail.",
          code: token === undefined ? "not_found" : "invalid_state",
        });
        return;
      }
      const revokedToken = markAsRevoked(token);
      tokens = tokens.map((oldToken) =>
        oldToken.id === tokenId ? revokedToken : oldToken,
      );
      await fulfillJson(route, 200, revokedToken);
    },
  );

  return {
    getCreateRequests: () => [...createRequests],
    countListRequests: () => listRequestCount,
    loseNextAnswer: () => {
      isNextAnswerLost = true;
    },
    revokeAllElsewhere: () => {
      tokens = tokens.map(markAsRevoked);
    },
  };
}
