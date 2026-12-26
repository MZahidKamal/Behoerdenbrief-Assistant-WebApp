/**
 * The end of an admin session that the API no longer accepts (SCREENS
 * S-16; SECURITY §4.2; API_DESIGN §2.2): after 8 hours only a new login
 * helps, because a token refresh keeps the session start.
 */
import { endBrowserSession } from "@/lib/browser-logout";

/**
 * End this browser's session, so the admin logs in again.
 *
 * It uses the scope `local` of the Logout button (useLogOut), but without
 * the deliberate-logout mark: ExpiredSessionHandler then leads to
 * `/login` with the admin page in `next` and the `session_ended` reason.
 * It makes no navigation of its own.
 *
 * @returns A promise that settles when the logout request has ended, or
 *   after three seconds.
 */
export async function signOutForNewAdminLogin(): Promise<void> {
  await endBrowserSession();
}
