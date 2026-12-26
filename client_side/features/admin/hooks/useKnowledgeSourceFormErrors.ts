/**
 * Hook with everything the three knowledge source forms do with errors
 * (SCREENS S-18; UI_DESIGN §11): the text of each error code, the error
 * summary that takes the focus after a failed submit, and the general error
 * above the form.
 */
import { useMessages, useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";

import {
  getKnowledgeSourceFieldErrors,
  type KnowledgeSourceFieldName,
} from "@/features/admin/knowledge-source-api-errors";
import { useApiErrorText } from "@/lib/api";
import { ApiError } from "@/lib/api/client";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";

/** One field that a form shows, in the order of the form. */
export type KnowledgeSourceFormField = {
  fieldName: KnowledgeSourceFieldName;
  /** The id of the control; the link of the error summary leads to it. */
  controlId: string;
  labelText: string;
  /** The error code of the field, or undefined without an error. */
  errorCode: string | undefined;
};

/**
 * Give the text of a request error that belongs to no field. Two codes have
 * their own text here, because the general one does not say what to do.
 *
 * @returns A function that turns an error into a text, or into null for an
 *   error that needs none: after a 401 or for a deleted account,
 *   ExpiredSessionHandler loads the login page.
 */
export function useKnowledgeSourceErrorText() {
  const translateSources = useTranslations("adminKnowledgeSources");
  const getApiErrorText = useApiErrorText();
  return (error: unknown): string | null => {
    if (
      error === null ||
      isEndedSessionError(error) ||
      isAccountDeletedError(error)
    ) {
      return null;
    }
    if (error instanceof ApiError && error.code === "invalid_state") {
      return translateSources("invalidStateText");
    }
    if (error instanceof ApiError && error.code === "not_found") {
      return translateSources("sourceGoneText");
    }
    return getApiErrorText(error);
  };
}

/**
 * Give the text of an error of "Index again". The text of `invalid_state`
 * for the forms speaks about saving and typed values, which are not here.
 *
 * @returns The same function as {@link useKnowledgeSourceErrorText}, with
 *   its own text for this code.
 */
export function useReindexErrorText() {
  const translateSources = useTranslations("adminKnowledgeSources");
  const getErrorText = useKnowledgeSourceErrorText();
  return (error: unknown): string | null =>
    error instanceof ApiError && error.code === "invalid_state"
      ? translateSources("reindexInvalidStateText")
      : getErrorText(error);
}

/**
 * Give the error texts and the error summary of one form.
 *
 * @param fields - The fields that the form shows now, with their errors.
 * @param requestError - The error of the last save, or null.
 * @param setFieldError - Puts an error code of the server at a field.
 * @returns `getErrorText` (of a field), `summaryItems`, `errorSummaryRef`,
 *   `generalErrorText`, and two functions for the failed submit:
 *   `showErrorSummary` and `showServerErrors`.
 */
export function useKnowledgeSourceFormErrors(
  fields: readonly KnowledgeSourceFormField[],
  requestError: unknown,
  setFieldError: (fieldName: KnowledgeSourceFieldName, code: string) => void,
) {
  const translateSources = useTranslations("adminKnowledgeSources");
  const translateErrors = useTranslations("errors");
  const translateFieldErrors = useTranslations("fieldErrors");
  const messages = useMessages();
  const getGeneralErrorText = useKnowledgeSourceErrorText();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);

  // After each failed submit, the focus moves to the error summary once it
  // is on the page (the summary can appear one render after the submit).
  useEffect(() => {
    const errorSummaryElement = errorSummaryRef.current;
    if (
      failedSubmitCount === focusedFailedSubmitCountRef.current ||
      errorSummaryElement === null
    ) {
      return;
    }
    focusedFailedSubmitCountRef.current = failedSubmitCount;
    errorSummaryElement.focus();
  });

  /** Give the text of an error code at one field. */
  function getCodeText(
    fieldName: KnowledgeSourceFieldName,
    errorCode: string,
  ): string {
    if (fieldName === "sourceUrl" && errorCode === "invalid_format") {
      return translateSources("sourceUrlFormatText");
    }
    if (fieldName === "file" && errorCode === "required") {
      return translateSources("fileRequiredText");
    }
    // The general text of this code also names pictures, which these forms
    // do not take (API_DESIGN §5.3).
    if (fieldName === "file" && errorCode === "unsupported_file_type") {
      return translateSources("fileTypeText");
    }
    // A code can come from the server, so only own keys of the messages
    // count; a code without a text gets the format text.
    if (Object.hasOwn(messages.fieldErrors, errorCode)) {
      return translateFieldErrors(errorCode as keyof Messages["fieldErrors"]);
    }
    if (Object.hasOwn(messages.errors, errorCode)) {
      return translateErrors(errorCode as keyof Messages["errors"]);
    }
    return translateFieldErrors("invalid_format");
  }

  /** Give the error text of a field, or undefined without an error. */
  function getErrorText(
    fieldName: KnowledgeSourceFieldName,
  ): string | undefined {
    const errorCode = fields.find(
      (field) => field.fieldName === fieldName,
    )?.errorCode;
    return errorCode === undefined
      ? undefined
      : getCodeText(fieldName, errorCode);
  }

  const summaryItems =
    failedSubmitCount === 0
      ? []
      : fields.flatMap(({ fieldName, controlId, labelText }) => {
          const errorText = getErrorText(fieldName);
          return errorText === undefined
            ? []
            : [
                {
                  targetId: controlId,
                  text: translateSources("errorSummaryItem", {
                    fieldLabel: labelText,
                    errorText,
                  }),
                },
              ];
        });

  const shownFieldNames = fields.map(({ fieldName }) => fieldName);
  const isFieldError =
    getKnowledgeSourceFieldErrors(requestError, shownFieldNames).length > 0;

  /** Show the error summary and move the focus to it. */
  function showErrorSummary() {
    setFailedSubmitCount((previousCount) => previousCount + 1);
  }

  /** Put the errors of the server at their fields; others stay general. */
  function showServerErrors(error: unknown) {
    const fieldErrors = getKnowledgeSourceFieldErrors(error, shownFieldNames);
    for (const { fieldName, code } of fieldErrors) {
      setFieldError(fieldName, code);
    }
    if (fieldErrors.length > 0) {
      showErrorSummary();
    }
  }

  return {
    getErrorText,
    summaryItems,
    errorSummaryRef,
    generalErrorText: isFieldError ? null : getGeneralErrorText(requestError),
    showErrorSummary,
    showServerErrors,
  };
}
