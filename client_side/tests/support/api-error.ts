/**
 * Shared test builder for an error answer of the API (API_DESIGN §3).
 */
import { ApiError } from "@/lib/api/client";

/**
 * Build an ApiError with the given status and code.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param instance - The path of the failed request.
 * @returns The error.
 */
export function buildApiError(
  status: number,
  code: string,
  instance = "/api/v1/admin/authorities",
): ApiError {
  return new ApiError({
    status,
    code,
    title: "Request failed",
    detail: null,
    instance,
    fieldErrors: [],
  });
}
