/**
 * The Supabase client for login only: login, logout, token refresh and
 * 2FA run in the browser with Supabase Auth (API_DESIGN §2.1,
 * ARCHITECTURE §7.7). All other data goes through the backend API
 * (`lib/api`), so this module gives out only the `auth` part of the
 * client (MEMORY D-052, D-145).
 */
import { createClient, type SupabaseClient } from "@supabase/supabase-js";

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

// A secret key starts with this text. It must never reach the browser,
// so the client refuses it (MEMORY D-052).
const supabaseSecretKeyPrefix = "sb_secret_";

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

// Create the client and keep only its auth part. The session stays in
// localStorage (30 days, SECURITY §4.2); tokens in the URL are never read
// by themselves, the reset-password task decides how to handle the link.
function createSupabaseAuthClient(): SupabaseAuthClient {
  const supabaseClient = createClient(
    getSupabaseUrl(),
    getSupabasePublishableKey(),
    {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: false,
      },
    },
  );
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
  browserSupabaseAuthClient ??= createSupabaseAuthClient();
  return browserSupabaseAuthClient;
}
