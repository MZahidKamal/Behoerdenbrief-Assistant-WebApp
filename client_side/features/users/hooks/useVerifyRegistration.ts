/**
 * Hook that sends the verification code to the API (API_DESIGN §4.2).
 */
import { useMutation } from "@tanstack/react-query";

import type { RegistrationVerificationRequest } from "@/features/users/verification-code-form-schema";
import { requestApi } from "@/lib/api";

/**
 * Give a mutation that sends `POST /api/v1/registrations/verify`.
 *
 * No access token is sent: the account is not confirmed yet, and the
 * API never returns a session (the user logs in afterwards).
 *
 * @returns The TanStack Query mutation; its `error` is an ApiError when
 *   the API refuses the code or cannot be reached.
 */
export function useVerifyRegistration() {
  return useMutation({
    mutationFn: (verificationRequest: RegistrationVerificationRequest) =>
      requestApi("/api/v1/registrations/verify", {
        method: "POST",
        body: verificationRequest,
      }),
  });
}
