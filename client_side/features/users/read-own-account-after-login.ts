/**
 * Read the own account right after a login (API_DESIGN §2.1, SCREENS
 * S-03). The password login and the 2FA code step both use it.
 */
import type { OwnAccount } from "@/features/users/login-redirect";
import { requestApi } from "@/lib/api";
import type { SupabaseAuthClient } from "@/lib/supabase";

/**
 * Send `GET /api/v1/me` with the token of the new login. When it fails,
 * the new session is ended again, so the browser never keeps a login the
 * page could not finish.
 *
 * @param supabaseAuthClient - The auth client that holds the new session.
 * @param accessToken - The access token of the new session.
 * @returns The own account.
 * @throws The ApiError of `GET /me`, after the session has ended.
 */
export async function readOwnAccountAfterLogin(
  supabaseAuthClient: SupabaseAuthClient,
  accessToken: string,
): Promise<OwnAccount> {
  try {
    return await requestApi("/api/v1/me", { method: "GET", accessToken });
  } catch (ownAccountError) {
    // Only this browser's session ends (scope "local"); its refresh
    // token is revoked by Supabase Auth.
    await supabaseAuthClient.signOut({ scope: "local" });
    throw ownAccountError;
  }
}
