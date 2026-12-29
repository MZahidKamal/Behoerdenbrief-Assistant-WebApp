/**
 * Hook with the state of the form for a new MCP access token (SCREENS S-23):
 * the typed texts, their errors, and the one request.
 */
import { useRef, useState } from "react";

import {
  LostTokenAnswerError,
  useCreateMcpAccessToken,
} from "@/features/admin/hooks/useMcpAccessTokenRequests";
import {
  readMcpTokenForm,
  type McpTokenFieldError,
  type McpTokenFieldErrors,
  type McpTokenFieldName,
} from "@/features/admin/mcp-access-token-rules";
import { getFieldErrorsByPointer } from "@/lib/api/field-errors";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";
import { useErrorSummaryFocus } from "@/lib/useErrorSummaryFocus";

const emptyTexts = { partnerName: "", lastDay: "" };
const noCheckedFields = { partnerName: false, lastDay: false };
const allCheckedFields = { partnerName: true, lastDay: true };

/** What the form tells the page. */
type McpTokenFormOptions = {
  /** Gets the full token once, to show it in the dialog. */
  showToken: (token: string, partnerName: string) => void;
  /** Called after a token was created, and after a lost answer. */
  onListChanged: () => void;
};

/** Give the errors that the server found at the fields. */
function readServerErrors(error: unknown): McpTokenFieldErrors {
  const serverErrors: McpTokenFieldErrors = {};
  for (const { fieldName, code } of getFieldErrorsByPointer(error, {
    "/partner_name": "partnerName",
    "/expires_at": "lastDay",
  } as const)) {
    if (fieldName === "lastDay") {
      // The page sends only real days, so the day is too early or too late.
      serverErrors.lastDay = "outOfRange";
    } else {
      const isKnownCode = code === "required" || code === "too_long";
      const nameError: McpTokenFieldError = isKnownCode
        ? code
        : "invalid_format";
      serverErrors.partnerName = nameError;
    }
  }
  return serverErrors;
}

/**
 * Give the state of the form.
 *
 * @param options - See {@link McpTokenFormOptions}.
 * @returns `texts`, `fieldErrors`, `isErrorSummaryShown` with its
 *   `errorSummaryRef`, `isRunning`, `isAnswerLost`, `formError` (any other
 *   error of the request, or null), and the functions `changeText`,
 *   `checkField` (after a field lost the focus) and `submit`.
 */
export function useMcpTokenForm({
  showToken,
  onListChanged,
}: McpTokenFormOptions) {
  const createMutation = useCreateMcpAccessToken(showToken);
  const [texts, setTexts] = useState(emptyTexts);
  const [checkedFields, setCheckedFields] = useState(noCheckedFields);
  const [serverErrors, setServerErrors] = useState<McpTokenFieldErrors>({});
  const [isSubmitRefused, setIsSubmitRefused] = useState(false);
  const { errorSummaryRef, focusErrorSummary } = useErrorSummaryFocus();
  // A state changes only with the next render. The ref stops a second click
  // before that, which would create a second token.
  const isRunningRef = useRef(false);

  const { request, errors } = readMcpTokenForm(texts);

  /** Give the error to show at a field, or undefined. */
  function getFieldError(fieldName: McpTokenFieldName) {
    const ownError = checkedFields[fieldName] ? errors[fieldName] : undefined;
    return ownError ?? serverErrors[fieldName];
  }
  const fieldErrors: McpTokenFieldErrors = {
    partnerName: getFieldError("partnerName"),
    lastDay: getFieldError("lastDay"),
  };
  const hasFieldError =
    fieldErrors.partnerName !== undefined || fieldErrors.lastDay !== undefined;

  /** Show the summary of the wrong fields and move the focus to it. */
  function refuseSubmit() {
    setIsSubmitRefused(true);
    focusErrorSummary();
  }

  /** Check the form and send it once. */
  async function submit(): Promise<void> {
    if (isRunningRef.current) {
      return;
    }
    setServerErrors({});
    if (request === null) {
      createMutation.reset();
      setCheckedFields(allCheckedFields);
      refuseSubmit();
      return;
    }

    isRunningRef.current = true;
    setCheckedFields(noCheckedFields);
    setIsSubmitRefused(false);
    try {
      await createMutation.mutateAsync(request);
      setTexts(emptyTexts);
      setCheckedFields(noCheckedFields);
      onListChanged();
    } catch (error) {
      if (error instanceof LostTokenAnswerError) {
        onListChanged();
      }
      const newServerErrors = readServerErrors(error);
      if (Object.keys(newServerErrors).length > 0) {
        setServerErrors(newServerErrors);
        refuseSubmit();
      }
    } finally {
      isRunningRef.current = false;
    }
  }

  const { error } = createMutation;
  // After a 401 or for a deleted account the login page loads; an error at a
  // field has its own text.
  const isErrorShownElsewhere =
    isEndedSessionError(error) ||
    isAccountDeletedError(error) ||
    Object.keys(readServerErrors(error)).length > 0;
  const isAnswerLost = error instanceof LostTokenAnswerError;

  return {
    texts,
    fieldErrors,
    isErrorSummaryShown: hasFieldError && isSubmitRefused,
    errorSummaryRef,
    isRunning: createMutation.isPending,
    isAnswerLost,
    formError: isErrorShownElsewhere || isAnswerLost ? null : error,
    changeText: (fieldName: McpTokenFieldName, text: string) => {
      setTexts((currentTexts) => ({ ...currentTexts, [fieldName]: text }));
      setServerErrors((currentErrors) => ({
        ...currentErrors,
        [fieldName]: undefined,
      }));
    },
    checkField: (fieldName: McpTokenFieldName) => {
      // Only the button asks for a missing name. The dialog with the new
      // token also takes the focus away from the field, which is empty then.
      if (texts[fieldName].trim() === "") {
        return;
      }
      setCheckedFields((currentFields) => ({
        ...currentFields,
        [fieldName]: true,
      }));
    },
    submit,
  };
}
