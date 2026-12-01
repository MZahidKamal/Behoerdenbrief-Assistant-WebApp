/**
 * Hook that turns an error into the text for its code in the current
 * UI language (API_DESIGN §3.5, MEMORY D-143).
 */
import { useMessages, useTranslations, type Messages } from "next-intl";

import { ApiError } from "@/lib/api/client";

/** One key of the `errors` group in the message files. */
type ErrorMessageKey = keyof Messages["errors"];

// The general text for unknown codes and for errors that are not an
// ApiError (UI_DESIGN §14).
const fallbackErrorMessageKey: ErrorMessageKey = "fallback";

/**
 * Give a function that finds the text for an error, for example the
 * `error` of a TanStack Query hook.
 *
 * @returns A function that takes any error and returns the text for its
 *   code, or the general text when there is no text for the code.
 */
export function useApiErrorText(): (error: unknown) => string {
  const translateError = useTranslations("errors");
  const errorMessages = useMessages().errors;

  return function getApiErrorText(error: unknown): string {
    // Only an ApiError has a code. Any other error, for example a bug in
    // our own code, gets the general text.
    if (!(error instanceof ApiError)) {
      return translateError(fallbackErrorMessageKey);
    }

    // The code comes from the network. It is used as a key only when it
    // is an own key of the `errors` texts, so a value like "constructor"
    // can never reach a built-in property of the object.
    if (!Object.hasOwn(errorMessages, error.code)) {
      return translateError(fallbackErrorMessageKey);
    }
    return translateError(error.code as ErrorMessageKey);
  };
}
