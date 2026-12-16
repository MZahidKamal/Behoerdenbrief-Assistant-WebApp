/**
 * Hook that asks the API to send a password reset email
 * (API_DESIGN §4.2).
 */
import { useMutation } from "@tanstack/react-query";

import type { PasswordResetRequest } from "@/features/users/password-reset-form-schemas";
import { requestApi } from "@/lib/api";

/**
 * Give a mutation that sends `POST /api/v1/password-resets`.
 *
 * The API answers `202` without a body for every email that passes the
 * checks, also when no email was sent, so the answer never shows whether
 * an account exists (SECURITY §4.1).
 *
 * @returns The TanStack Query mutation; its `error` is an ApiError when
 *   the API refuses the request or cannot be reached.
 */
export function useRequestPasswordReset() {
  return useMutation({
    mutationFn: (passwordResetRequest: PasswordResetRequest) =>
      requestApi("/api/v1/password-resets", {
        method: "POST",
        body: passwordResetRequest,
      }),
  });
}
