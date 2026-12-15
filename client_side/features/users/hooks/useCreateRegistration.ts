/**
 * Hook that sends a registration to the API (API_DESIGN §4.2).
 */
import { useMutation } from "@tanstack/react-query";

import type { RegistrationRequest } from "@/features/users/registration-form-schema";
import { requestApi } from "@/lib/api";

/**
 * Give a mutation that sends `POST /api/v1/registrations`.
 *
 * No access token is sent, because the person has no account yet. The
 * query client does not retry mutations, so one submit never sends a
 * registration twice.
 *
 * @returns The TanStack Query mutation; its `error` is an ApiError when
 *   the API refuses the registration or cannot be reached.
 */
export function useCreateRegistration() {
  return useMutation({
    mutationFn: (registrationRequest: RegistrationRequest) =>
      requestApi("/api/v1/registrations", {
        method: "POST",
        body: registrationRequest,
      }),
  });
}
