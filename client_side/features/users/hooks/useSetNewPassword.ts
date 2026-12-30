/**
 * Hook that sends the new password of a password reset to the API and
 * then ends the recovery session (API_DESIGN §2.1, §4.3; SCREENS S-06;
 * MEMORY D-170, D-236).
 */
import { useMutation } from "@tanstack/react-query";

import { RecoveryLinkFailedError } from "@/features/users/password-reset-errors";
import type { PasswordChangeRequest } from "@/features/users/password-reset-form-schemas";
import { requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { endBrowserSession } from "@/lib/browser-logout";
import {
  isEndedSessionError,
  rememberPasswordChangedLogout,
  takePasswordChangedLogout,
} from "@/lib/session-end";

// The status that stands for a missing recovery session: the page shows
// the "link does not work" text.
const missingSessionStatus = 401;

/**
 * Give a mutation that sends `POST /api/v1/me/password` with the access
 * token of the recovery session, then logs out of this browser.
 *
 * The backend sets the password and ends all other sessions (MEMORY
 * D-194). This browser's session ends with scope `local`; the mark tells
 * ExpiredSessionHandler to open the login page with the
 * "password changed" message.
 *
 * @returns The TanStack Query mutation. Its `error` is an ApiError when
 *   the API refused the password, or a RecoveryLinkFailedError when there
 *   is no session.
 */
export function useSetNewPassword() {
  const { getAccessToken } = useAuthSession();

  return useMutation({
    mutationFn: async (
      passwordChangeRequest: PasswordChangeRequest,
    ): Promise<void> => {
      const accessToken = await getAccessToken().catch((error: unknown) => {
        // Without a session the link has to be opened again. A session that
        // could not be refreshed now keeps its network error.
        throw isEndedSessionError(error)
          ? new RecoveryLinkFailedError(missingSessionStatus)
          : error;
      });

      await requestApi("/api/v1/me/password", {
        method: "POST",
        accessToken,
        body: passwordChangeRequest,
      });

      rememberPasswordChangedLogout();
      try {
        await endBrowserSession();
      } catch (logoutError) {
        // The logout did not finish, so the mark must not stay for a
        // later ended session.
        takePasswordChangedLogout();
        throw logoutError;
      }
    },
  });
}
