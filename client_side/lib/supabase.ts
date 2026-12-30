/**
 * The Supabase client for login only: login, logout, token refresh and
 * 2FA run in the browser with Supabase Auth (API_DESIGN §2.1,
 * ARCHITECTURE §7.7). All other data goes through the backend API
 * (`lib/api`), so this module gives out only the `auth` part of the
 * client (MEMORY D-052, D-145).
 */
import { createClient, type SupabaseClient } from "@supabase/supabase-js";

import { requestSupabaseAuth } from "@/lib/auth-request";
import { supabaseSecretKeyPrefix } from "@/lib/public-settings";
import { createSessionStorage } from "@/lib/session-storage";

/**
 * Supabase types that other files need. ESLint blocks `@supabase/*`
 * imports outside this file, so they are re-exported here (MEMORY D-145).
 * `Session` is the login session with its tokens; `User` is the logged-in
 * user without tokens; `AuthChangeEvent` names what changed, for example
 * `SIGNED_OUT` or `TOKEN_REFRESHED`.
 */
export type { AuthChangeEvent, Session, User } from "@supabase/supabase-js";

/** The auth part of the Supabase client; the only part the app uses. */
export type SupabaseAuthClient = SupabaseClient["auth"];

// The one auth client of the browser. It is created on first use and
// then kept, so there is only one session and one token refresh timer.
let browserSupabaseAuthClient: SupabaseAuthClient | undefined;

// Read the Supabase URL. The variable is written out in full on purpose:
// Next.js puts its value into the browser code only in this exact form.
function getSupabaseUrl(): string {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
  if (!supabaseUrl) {
    throw new Error("NEXT_PUBLIC_SUPABASE_URL is not set.");
  }
  return supabaseUrl;
}

// Read the publishable key and refuse a secret key (sb_secret_...).
// The error text never contains the key itself.
function getSupabasePublishableKey(): string {
  const supabasePublishableKey =
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!supabasePublishableKey) {
    throw new Error("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY is not set.");
  }
  if (supabasePublishableKey.startsWith(supabaseSecretKeyPrefix)) {
    throw new Error(
      "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY holds a secret key. " +
        "Use the publishable key (sb_publishable_...).",
    );
  }
  return supabasePublishableKey;
}

// The localStorage key of the session. It is the default of supabase-js, set
// here by ourselves, so an update of the library can neither move it away
// from lib/session-storage.ts nor log out every user.
function getSessionStorageKey(supabaseUrl: string): string {
  const [firstHostPart] = new URL(supabaseUrl).hostname.split(".");
  return `sb-${firstHostPart}-auth-token`;
}

// Create the client and keep only its auth part. The session stays in
// localStorage (30 days, SECURITY §4.2); tokens in the URL are never read
// by themselves, the reset-password task decides how to handle the link.
// Each request has a time limit (lib/auth-request.ts).
function createSupabaseAuthClient(
  autoRefreshToken: boolean,
): SupabaseAuthClient {
  const supabaseUrl = getSupabaseUrl();
  const supabasePublishableKey = getSupabasePublishableKey();
  const storageKey = getSessionStorageKey(supabaseUrl);
  const supabaseClient = createClient(supabaseUrl, supabasePublishableKey, {
    auth: {
      persistSession: true,
      autoRefreshToken,
      detectSessionInUrl: false,
      storageKey,
      storage: createSessionStorage(storageKey),
    },
    global: { fetch: requestSupabaseAuth },
  });
  return supabaseClient.auth;
}

/**
 * Get the Supabase auth client of the browser.
 * Call it only in an effect or an event handler, never during render:
 * a Client Component is also rendered on the server, and there this
 * function throws. So the server never holds a user's session.
 *
 * @returns The auth part of the one Supabase client of the browser.
 * @throws Error on the server, when a variable is missing, or when the
 *   key is a secret key.
 */
export function getSupabaseAuthClient(): SupabaseAuthClient {
  // Server render: there is no window, and no session may live here.
  if (typeof window === "undefined") {
    throw new Error(
      "The Supabase auth client works only in the browser. " +
        "Call it in an effect or an event handler, never during render.",
    );
  }

  // Browser: create the client once, then reuse it.
  browserSupabaseAuthClient ??= createSupabaseAuthClient(true);
  return browserSupabaseAuthClient;
}

// The running try of the temporary client, so there is only one at a time.
let runningTemporaryRefresh: Promise<void> | undefined;

/**
 * Refresh the stored session with a second client that lives only for this
 * one try. The one client of the browser gives a failed refresh again for 60
 * seconds without a request. The second one works like another tab: it saves
 * the new session in the same storage, and tells the first client about it.
 *
 * @returns Nothing. Read the storage afterwards to see how the try ended.
 */
export function refreshWithTemporaryClient(): Promise<void> {
  runningTemporaryRefresh ??= (async () => {
    const temporaryClient = createSupabaseAuthClient(false);
    try {
      await temporaryClient.getSession();
    } finally {
      // Only now: `dispose` does not stop a refresh that still runs, and the
      // first client would then never hear of the new session.
      await temporaryClient.dispose();
      runningTemporaryRefresh = undefined;
    }
  })();
  return runningTemporaryRefresh;
}
