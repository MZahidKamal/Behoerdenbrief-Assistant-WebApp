/**
 * The access token of the next request (SECURITY §4.2). When the token is too
 * old and no new one comes in time, the session is still stored: only a
 * missing session or a clear refusal of the server ends it.
 */
import { ApiError, networkErrorCode } from "@/lib/api/client";
import {
  authRequestLimitInMilliseconds,
  getRefreshActivityCount,
} from "@/lib/auth-request";
import { isStoredSessionGone, readStoredSession } from "@/lib/session-storage";
import {
  getSupabaseAuthClient,
  refreshWithTemporaryClient,
} from "@/lib/supabase";
import { waitAtMost } from "@/lib/time-limit";

// auth-js refreshes a token that ends sooner than this
// (`EXPIRY_MARGIN_MS`), so the app does not use it from the storage either.
const expiryMarginInMilliseconds = 90_000;

/**
 * The session is still stored, but it could not be refreshed now. The pages
 * show it like a request that did not reach the server.
 */
export class SessionUnavailableError extends ApiError {
  /** Create the error with the code of a network error. */
  constructor() {
    super({
      status: 0,
      code: networkErrorCode,
      title: "The session could not be refreshed now.",
      detail: null,
      instance: null,
      fieldErrors: [],
    });
    this.name = "SessionUnavailableError";
  }
}

/**
 * Read the stored access token when it is still good. It can come from
 * another tab that has refreshed the session.
 *
 * @returns The token, or undefined when there is none or it is too old.
 */
export function readUsableStoredToken(): string | undefined {
  const session = readStoredSession();
  const isUsable =
    session !== null &&
    session.expires_at * 1000 - Date.now() > expiryMarginInMilliseconds;
  return isUsable ? session.access_token : undefined;
}

/** Send one refresh of our own, without the memory of auth-js. */
async function readTokenAfterNewTry(): Promise<string | undefined> {
  // How it failed does not matter: the storage shows what is left.
  await waitAtMost(
    refreshWithTemporaryClient().catch(() => undefined),
    authRequestLimitInMilliseconds,
  );
  const accessToken = readUsableStoredToken();
  if (accessToken === undefined && !isStoredSessionGone()) {
    throw new SessionUnavailableError();
  }
  return accessToken;
}

/**
 * Get an access token that the server still takes. It refreshes the session
 * when needed.
 *
 * @returns The token, or undefined when there is no session.
 * @throws SessionUnavailableError when the session is still stored but could
 *   not be refreshed in time.
 */
export async function getFreshAccessToken(): Promise<string | undefined> {
  // The client comes first, because it sets the place of the session.
  const authClient = getSupabaseAuthClient();
  const storedToken = readUsableStoredToken();
  if (storedToken !== undefined) {
    return storedToken;
  }

  const activityCountBefore = getRefreshActivityCount();
  const answer = await waitAtMost(
    authClient.getSession(),
    authRequestLimitInMilliseconds,
  );
  const accessToken =
    answer?.data.session?.access_token ?? readUsableStoredToken();
  if (accessToken !== undefined) {
    return accessToken;
  }
  if (answer?.error === null || isStoredSessionGone()) {
    return undefined;
  }

  // auth-js answered from its memory of a failed refresh.
  if (
    answer !== undefined &&
    getRefreshActivityCount() === activityCountBefore &&
    readStoredSession() !== null
  ) {
    return readTokenAfterNewTry();
  }
  throw new SessionUnavailableError();
}

/**
 * Try the refresh again at once, for the button "Try again". It also works
 * while auth-js still waits for its own next try.
 *
 * @returns The token, or undefined when there is no session.
 * @throws SessionUnavailableError when it did not work in time again.
 */
export async function retrySessionRefresh(): Promise<string | undefined> {
  getSupabaseAuthClient();
  if (readStoredSession() === null) {
    return getFreshAccessToken();
  }
  return readUsableStoredToken() ?? readTokenAfterNewTry();
}
