/**
 * The rules of the MCP access tokens page without React (SCREENS S-23;
 * API_DESIGN §5.9): the state of a token, the check of the form, and the
 * question if an answer was lost.
 */
import type {
  McpAccessToken,
  McpAccessTokenCreateRequest,
} from "@/features/admin/admin-list-types";
import {
  ApiError,
  networkErrorCode,
  unexpectedResponseErrorCode,
} from "@/lib/api/client";
import { getEndOfBerlinDay, getTodayInBerlin } from "@/lib/berlin-date";
import { readGermanDate } from "@/lib/german-date-input";
import { createTrimmedTextSchema } from "@/lib/text-field-schemas";

/** The one state that a card shows. */
export type McpAccessTokenState = "valid" | "expired" | "revoked";

/**
 * Give the state of a token. Only the server decides if a token is valid; the
 * clock of the browser can be wrong.
 *
 * @param token - The token of the list.
 * @returns The state. Revoked counts more than expired.
 */
export function getMcpAccessTokenState(
  token: Pick<McpAccessToken, "is_valid" | "revoked_at">,
): McpAccessTokenState {
  if (token.revoked_at !== null) {
    return "revoked";
  }
  return token.is_valid ? "valid" : "expired";
}

/** The two fields of the form. */
export type McpTokenFieldName = "partnerName" | "lastDay";

/** What the admin typed. */
export type McpTokenFormTexts = Record<McpTokenFieldName, string>;

/** Why a field cannot be used. */
export type McpTokenFieldError =
  | "required"
  | "too_long"
  // Only the server gives this one, for a character that it does not take.
  | "invalid_format"
  | "invalidFormat"
  | "invalidDate"
  | "outOfRange";

/** The errors of the fields; a right field is missing. */
export type McpTokenFieldErrors = Partial<
  Record<McpTokenFieldName, McpTokenFieldError>
>;

// The latest day that the server takes (API_DESIGN §5.9).
const latestDay = "2100-12-31";

const partnerNameSchema = createTrimmedTextSchema(100);

/** Read the last day: the end of this day, null for no day, or its error. */
function readExpiry(
  dayText: string,
): { expiresAt: string | null } | { error: McpTokenFieldError } {
  const dateReading = readGermanDate(dayText);
  if (dateReading.kind === "empty") {
    return { expiresAt: null };
  }
  if (dateReading.kind !== "date") {
    return { error: dateReading.kind };
  }
  const { isoDate } = dateReading;
  // Today is allowed: the token is valid until the end of the day. ISO days
  // sort like the days they show.
  return isoDate < getTodayInBerlin(new Date()) || isoDate > latestDay
    ? { error: "outOfRange" }
    : { expiresAt: getEndOfBerlinDay(isoDate) };
}

/**
 * Check the form.
 *
 * @param texts - What the admin typed.
 * @returns The body to send, or null with the error of each wrong field.
 */
export function readMcpTokenForm(texts: McpTokenFormTexts): {
  request: McpAccessTokenCreateRequest | null;
  errors: McpTokenFieldErrors;
} {
  const partnerName = partnerNameSchema.safeParse(texts.partnerName);
  const expiry = readExpiry(texts.lastDay);
  if (partnerName.success && !("error" in expiry)) {
    return {
      request: {
        partner_name: partnerName.data,
        expires_at: expiry.expiresAt,
      },
      errors: {},
    };
  }
  return {
    request: null,
    errors: {
      partnerName: partnerName.success
        ? undefined
        : (partnerName.error.issues[0].message as "required" | "too_long"),
      lastDay: "error" in expiry ? expiry.error : undefined,
    },
  };
}

/**
 * Tell if the answer to a sent request was lost, so the server may have done
 * the work. Only a clear refusal of our API (4xx with its code) says that
 * nothing was done.
 *
 * @param error - The error of the request.
 * @returns True for a network error, a timeout, a 5xx, or an answer that
 *   cannot be read.
 */
export function isAnswerLost(error: unknown): boolean {
  const isClearRefusal =
    error instanceof ApiError &&
    error.status >= 400 &&
    error.status < 500 &&
    error.code !== networkErrorCode &&
    error.code !== unexpectedResponseErrorCode;
  return !isClearRefusal;
}
