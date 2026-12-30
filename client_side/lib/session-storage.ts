/**
 * The place of the login session in the browser (SECURITY §4.2). Supabase
 * Auth gets it through its public option `storage`, and it is `localStorage`
 * like the default. The app needs it for the end of a session: it can remove
 * the session itself, and a page whose session has ended saves no new one. A
 * login that was still on its way would else bring a session back, because
 * auth-js guards only a refresh against that (`_callRefreshToken`).
 */

import type { Session } from "@/lib/supabase";

/** The three functions that Supabase Auth calls (`SupportedStorage`). */
export type SessionStorage = {
  getItem: (key: string) => string | null;
  setItem: (key: string, value: string) => void;
  removeItem: (key: string) => void;
};

// The key of the session, or null while Supabase does not use this storage.
let sessionKey: string | null = null;

// True after the end of a session, until the next page loads.
let isNewSessionRefused = false;

/** Check that this browser lets the app write (a setting can forbid it). */
function canUseLocalStorage(): boolean {
  const probeKey = "session-storage-probe";
  try {
    window.localStorage.setItem(probeKey, probeKey);
    window.localStorage.removeItem(probeKey);
    return true;
  } catch {
    return false;
  }
}

/**
 * Create the storage of the session.
 *
 * @param storageKey - The key that Supabase uses for the session.
 * @returns The storage, or undefined when the browser has none. Supabase then
 *   keeps the session in the memory of the page.
 */
export function createSessionStorage(
  storageKey: string,
): SessionStorage | undefined {
  if (!canUseLocalStorage()) {
    return undefined;
  }
  sessionKey = storageKey;
  return {
    getItem: (key) => window.localStorage.getItem(key),
    setItem: (key, value) => {
      if (key === storageKey && isNewSessionRefused) {
        // Supabase then tells nobody about this session, also no other tab.
        throw new Error("The session of this page has ended.");
      }
      window.localStorage.setItem(key, value);
    },
    removeItem: (key) => window.localStorage.removeItem(key),
  };
}

/**
 * Save no new session on this page any more. Only a page that loads the login
 * page next may call it.
 */
export function refuseNewSessions(): void {
  isNewSessionRefused = true;
}

/**
 * Tell whether the browser holds no session any more, for example after a
 * logout in another tab.
 *
 * @returns False also when Supabase does not use this storage.
 */
export function isStoredSessionGone(): boolean {
  return (
    sessionKey !== null && window.localStorage.getItem(sessionKey) === null
  );
}

/** A stored session. Supabase always saves the end of its access token. */
export type StoredSession = Session & { expires_at: number };

// Checks the parts that the app reads by itself.
function isStoredSession(content: unknown): content is StoredSession {
  const session = content as Partial<StoredSession> | null;
  return (
    typeof session?.access_token === "string" &&
    typeof session.refresh_token === "string" &&
    typeof session.expires_at === "number" &&
    typeof session.user?.id === "string"
  );
}

/**
 * Read the session that the browser holds now, also one of another tab. It
 * needs no request and no waiting, and its access token can be too old.
 *
 * @returns The session, or null when there is none, when it is broken, or when
 *   Supabase does not use this storage.
 */
export function readStoredSession(): StoredSession | null {
  if (sessionKey === null) {
    return null;
  }
  try {
    const content: unknown = JSON.parse(
      window.localStorage.getItem(sessionKey) ?? "null",
    );
    return isStoredSession(content) ? content : null;
  } catch {
    return null;
  }
}

/**
 * Remove the session from the browser. The other tabs get a `storage` event.
 *
 * @throws Error when the browser storage refuses it.
 */
export function removeStoredSession(): void {
  if (sessionKey === null) {
    return;
  }
  window.localStorage.removeItem(sessionKey);
  if (!isStoredSessionGone()) {
    throw new Error("The browser did not remove the session.");
  }
}
