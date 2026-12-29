import type { Route } from "@playwright/test";

/**
 * Give the CORS headers for a mocked answer. The page runs on port 3100
 * and the invented services on other ports, so every answer is
 * cross-origin and the browser checks these headers.
 *
 * @param route - The intercepted request.
 * @returns The CORS headers that let the page read the answer.
 */
function buildCorsHeaders(route: Route): Record<string, string> {
  const requestHeaders = route.request().headers();
  return {
    "access-control-allow-origin": requestHeaders["origin"] ?? "*",
    "access-control-allow-credentials": "true",
    "access-control-allow-methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
    "access-control-allow-headers":
      requestHeaders["access-control-request-headers"] ?? "*",
  };
}

// Fill `instance` of a Problem Details body with the path of the request,
// as the real API always does (API_DESIGN §3.1). ExpiredSessionHandler tells
// an admin endpoint from a user endpoint by it.
function addProblemInstance(route: Route, body: unknown): unknown {
  const isProblem =
    typeof body === "object" &&
    body !== null &&
    "type" in body &&
    body.type === "about:blank";
  if (!isProblem) {
    return body;
  }
  return { instance: new URL(route.request().url()).pathname, ...body };
}

/**
 * Answer an intercepted request with JSON, or answer its CORS preflight.
 * A Problem Details body gets the request path as its `instance`.
 *
 * @param route - The intercepted request.
 * @param status - The HTTP status of the answer.
 * @param body - The JSON body; none for an empty answer such as 204.
 */
export async function fulfillJson(
  route: Route,
  status: number,
  body?: unknown,
): Promise<void> {
  if (route.request().method() === "OPTIONS") {
    await route.fulfill({ status: 204, headers: buildCorsHeaders(route) });
    return;
  }
  await route.fulfill({
    status,
    headers: buildCorsHeaders(route),
    contentType: "application/json",
    body:
      body === undefined ? "" : JSON.stringify(addProblemInstance(route, body)),
  });
}

/**
 * Answer an intercepted file download with the bytes of a ZIP file, with the
 * headers of the API (API_DESIGN §4.7).
 *
 * @param route - The intercepted request.
 * @param fileBytes - The bytes of the file.
 */
export async function fulfillFile(
  route: Route,
  fileBytes: Buffer,
): Promise<void> {
  await route.fulfill({
    status: 200,
    headers: { ...buildCorsHeaders(route), "cache-control": "no-store" },
    contentType: "application/zip",
    body: fileBytes,
  });
}

/**
 * Answer only the CORS preflight of a request and never the request
 * itself, so the page stays in its waiting state.
 *
 * @param route - The intercepted request.
 */
export async function answerOnlyThePreflight(route: Route): Promise<void> {
  if (route.request().method() === "OPTIONS") {
    await fulfillJson(route, 204);
  }
}
