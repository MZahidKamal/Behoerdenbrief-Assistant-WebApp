/**
 * API access: the fetch client and the API types generated from the
 * backend's OpenAPI document, and the hook for error texts
 * (ARCHITECTURE §6, RULES §5). Features import only from here; the
 * untyped `sendApiRequest` is left out on purpose (MEMORY D-144).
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
} from "@/lib/api/client";
export { downloadApiFile } from "@/lib/api/download-client";
export { UploadResultUnknownError, uploadToApi } from "@/lib/api/upload-client";
export { useApiErrorText } from "@/lib/api/useApiErrorText";
export { getFieldErrorsByPointer } from "@/lib/api/field-errors";
export type { FormFieldError } from "@/lib/api/field-errors";
