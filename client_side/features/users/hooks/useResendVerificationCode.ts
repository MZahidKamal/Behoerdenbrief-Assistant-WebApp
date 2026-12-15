/**
 * Hook that asks the API to send the verification code again
 * (API_DESIGN §4.2).
 */
import { useMutation } from "@tanstack/react-query";

import type { VerificationCodeResendRequest } from "@/features/users/verification-code-form-schema";
import { requestApi } from "@/lib/api";

/**
 * Give a mutation that sends `POST /api/v1/registrations/verification-code`.
 *
 * The API always answers `202` without a body, also when no code was
 * sent, so the answer never shows whether an account exists.
 *
 * @returns The TanStack Query mutation; its `error` is an ApiError when
 *   the API refuses the request or cannot be reached.
 */
export function useResendVerificationCode() {
  return useMutation({
    mutationFn: (resendRequest: VerificationCodeResendRequest) =>
      requestApi("/api/v1/registrations/verification-code", {
        method: "POST",
        body: resendRequest,
      }),
  });
}
