"use client";

/**
 * The form for a new MCP access token (SCREENS S-23; API_DESIGN §5.9): the
 * partner and an optional last day. A lost answer has its own text, because a
 * token may exist then that nobody has seen.
 */
import { useTranslations } from "next-intl";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useMcpTokenForm } from "@/features/admin/hooks/useMcpTokenForm";
import type { McpTokenFieldName } from "@/features/admin/mcp-access-token-rules";
import { useApiErrorText } from "@/lib/api";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";

/** The id of the button that creates a token; it gets the focus back. */
export const createMcpTokenButtonId = "create-mcp-token";

const formTitleId = "mcp-token-form-title";

// The two fields in their order, with their ids and message keys.
const formFields = [
  {
    fieldName: "partnerName",
    fieldId: "mcp-token-partner",
    labelKey: "partnerLabel",
    hintKey: "partnerHint",
  },
  {
    fieldName: "lastDay",
    fieldId: "mcp-token-last-day",
    labelKey: "lastDayLabel",
    hintKey: "lastDayHint",
  },
] as const;

/** The props of {@link McpTokenForm}. */
type McpTokenFormProps = {
  /** Gets the full token once, to show it in the dialog. */
  showToken: (token: string, partnerName: string) => void;
  /** Called when the list must load again. */
  onListChanged: () => void;
};

/**
 * Show the form.
 *
 * @param props - See {@link McpTokenFormProps}.
 * @returns The form with its title.
 */
export function McpTokenForm({ showToken, onListChanged }: McpTokenFormProps) {
  const translateTokens = useTranslations("adminMcpTokens");
  const translateLists = useTranslations("adminLists");
  const translateFieldErrors = useTranslations("fieldErrors");
  const getApiErrorText = useApiErrorText();
  const { errorSummaryRef, ...tokenForm } = useMcpTokenForm({
    showToken,
    onListChanged,
  });

  /** Give the error text of a field, or undefined without one. */
  function getErrorText(fieldName: McpTokenFieldName): string | undefined {
    const fieldError = tokenForm.fieldErrors[fieldName];
    switch (fieldError) {
      case undefined:
        return undefined;
      case "invalidFormat":
        return translateLists("periodFormatText");
      case "invalidDate":
        return translateLists("periodDateText");
      case "outOfRange":
        return translateTokens("lastDayRangeText");
      default:
        return translateFieldErrors(fieldError);
    }
  }

  return (
    // The fields have no name, so the browser itself never sends them.
    <form
      noValidate
      method="post"
      aria-labelledby={formTitleId}
      onSubmit={(event) => {
        event.preventDefault();
        void tokenForm.submit();
      }}
      className="flex min-w-0 flex-col gap-4"
    >
      <h2 id={formTitleId} className="text-h3 text-foreground">
        {translateTokens("createTitle")}
      </h2>

      {tokenForm.isErrorSummaryShown && (
        <ErrorSummary
          ref={errorSummaryRef}
          title={translateLists("errorSummaryTitle")}
          items={formFields.flatMap(({ fieldName, fieldId, labelKey }) => {
            const errorText = getErrorText(fieldName);
            return errorText === undefined
              ? []
              : [
                  {
                    targetId: fieldId,
                    text: translateLists("errorSummaryItem", {
                      fieldLabel: translateTokens(labelKey),
                      errorText,
                    }),
                  },
                ];
          })}
        />
      )}
      {tokenForm.isAnswerLost && (
        <Alert variant="error">
          <AlertTitle>{translateTokens("lostAnswerTitle")}</AlertTitle>
          <AlertDescription>
            {translateTokens("lostAnswerText")}
          </AlertDescription>
        </Alert>
      )}
      {tokenForm.formError !== null && (
        <Alert variant="error">
          <AlertTitle>{translateTokens("createErrorTitle")}</AlertTitle>
          <AlertDescription>
            {getApiErrorText(tokenForm.formError)}
          </AlertDescription>
        </Alert>
      )}

      <div className="grid min-w-0 grid-cols-1 items-start gap-4 md:grid-cols-2">
        {formFields.map(({ fieldName, fieldId, labelKey, hintKey }) => {
          const errorText = getErrorText(fieldName);
          return (
            <Field key={fieldName}>
              <Label htmlFor={fieldId}>{translateTokens(labelKey)}</Label>
              <Input
                id={fieldId}
                type="text"
                autoComplete="off"
                value={tokenForm.texts[fieldName]}
                aria-required={fieldName === "partnerName" || undefined}
                aria-invalid={errorText !== undefined || undefined}
                aria-describedby={joinDescriptionIds([
                  errorText !== undefined && `${fieldId}-error`,
                  `${fieldId}-hint`,
                ])}
                onChange={(event) => {
                  tokenForm.changeText(fieldName, event.target.value);
                }}
                onBlur={() => {
                  tokenForm.checkField(fieldName);
                }}
              />
              <FieldMessages
                errorId={`${fieldId}-error`}
                errorText={errorText}
                hintId={`${fieldId}-hint`}
                hintText={translateTokens(hintKey)}
              />
            </Field>
          );
        })}
      </div>

      {/* While the request runs, the button keeps the focus and still catches
          the mouse (MEMORY K-122). */}
      <Button
        id={createMcpTokenButtonId}
        type="submit"
        className="data-disabled:aria-busy:pointer-events-auto md:self-start"
        isLoading={tokenForm.isRunning}
        focusableWhenDisabled
        onMouseDown={keepFieldFocusOnMouseDown}
      >
        {translateTokens("createButton")}
      </Button>
    </form>
  );
}
