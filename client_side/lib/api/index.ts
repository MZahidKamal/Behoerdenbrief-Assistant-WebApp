/**
 * API access: the fetch client and the API types generated from the
 * backend's OpenAPI document, and the hook for error texts
 * (ARCHITECTURE §6, RULES §5).
 */
export {
  ApiError,
  networkErrorCode,
  requestApi,
  unexpectedResponseErrorCode,
} from "@/lib/api/client";
export type {
  ApiErrorFields,
  ApiFieldError,
  ApiRequestMethod,
  ApiRequestOptions,
} from "@/lib/api/client";
export { useApiErrorText } from "@/lib/api/useApiErrorText";
