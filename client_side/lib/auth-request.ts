/**
 * The way of each request to Supabase Auth (SECURITY §4.2). The library has no
 * time limit of its own, so a silent server would leave a page or a button
 * waiting for ever. `lib/supabase.ts` gives `requestSupabaseAuth` to the
 * library through its public option `global.fetch`.
 */

/** How long one request may take, from its start to the end of its body. */
export const authRequestLimitInMilliseconds = 10_000;

// Answers that say "not now": a timeout, a too early request, too many
// requests. auth-js would read them as a refusal and remove the session.
const notNowStatuses = [408, 425, 429];

// A `Response` with one of these statuses must have no body.
const statusesWithoutBody = [204, 205, 304];

// Goes up at the start and at the end of each request for a new token.
let refreshActivityCount = 0;

/**
 * Get a number that changes with each start and each end of a refresh request.
 * When it stays the same, auth-js has answered from its memory: it gives a
 * failed refresh again for 60 seconds without a request.
 */
export function getRefreshActivityCount(): number {
  return refreshActivityCount;
}

function isRefreshRequest(input: RequestInfo | URL): boolean {
  const url = new URL(input instanceof Request ? input.url : input);
  return (
    url.pathname.endsWith("/token") &&
    url.searchParams.get("grant_type") === "refresh_token"
  );
}

/** Tell whether a body is a JSON object, as each error of Supabase Auth is. */
function isJsonObject(body: ArrayBuffer): boolean {
  try {
    const content: unknown = JSON.parse(new TextDecoder().decode(body));
    return (
      typeof content === "object" && content !== null && !Array.isArray(content)
    );
  } catch {
    return false;
  }
}

/**
 * Tell whether a refused refresh says nothing about the session. A `4xx`
 * without a JSON object comes from something between the browser and the
 * server, for example a proxy. auth-js itself tries again after a `5xx`.
 */
function isRefreshOnlyDelayed(status: number, body: ArrayBuffer): boolean {
  return (
    notNowStatuses.includes(status) ||
    (status >= 400 && status < 500 && !isJsonObject(body))
  );
}

/** Send a request and read its whole answer inside the time limit. */
async function fetchWithinLimit(
  input: RequestInfo | URL,
  init: RequestInit | undefined,
): Promise<{ response: Response; body: ArrayBuffer }> {
  const abortController = new AbortController();
  const abortRequest = (): void => abortController.abort();
  const timeoutId = setTimeout(abortRequest, authRequestLimitInMilliseconds);

  // `AbortSignal.any` would join the two signals, but Safari has it only
  // since 17.4 (MEMORY D-355).
  const callerSignal = init?.signal;
  if (callerSignal?.aborted) {
    abortRequest();
  }
  callerSignal?.addEventListener("abort", abortRequest);

  try {
    const response = await fetch(input, {
      ...init,
      signal: abortController.signal,
    });
    return { response, body: await response.arrayBuffer() };
  } finally {
    clearTimeout(timeoutId);
    callerSignal?.removeEventListener("abort", abortRequest);
  }
}

/**
 * Send one request to Supabase Auth, like `fetch`, but with a time limit for
 * the whole answer.
 *
 * @param input - The address of the request.
 * @param init - The options of the request. A signal in it still works.
 * @returns The answer, with its body already read.
 * @throws Error when there was no whole answer in time, or when a refresh was
 *   only delayed and not refused. auth-js then keeps the session.
 */
export async function requestSupabaseAuth(
  input: RequestInfo | URL,
  init?: RequestInit,
): Promise<Response> {
  const isRefresh = isRefreshRequest(input);
  if (isRefresh) {
    refreshActivityCount += 1;
  }
  try {
    const { response, body } = await fetchWithinLimit(input, init);
    if (isRefresh && isRefreshOnlyDelayed(response.status, body)) {
      throw new Error("Supabase Auth could not refresh the session now.");
    }
    return new Response(
      statusesWithoutBody.includes(response.status) ? null : body,
      {
        status: response.status,
        statusText: response.statusText,
        headers: response.headers,
      },
    );
  } finally {
    if (isRefresh) {
      refreshActivityCount += 1;
    }
  }
}
