"use client";

/**
 * The code form of the 2FA settings (SCREENS S-13; PRD A-03; MEMORY
 * D-292): one field for the 6-digit code from the authenticator app, a
 * submit button and Cancel. It uses only Design System v1.1 parts.
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { Button } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  secondFactorCodeFormSchema,
  type SecondFactorCodeFormInput,
  type SecondFactorCodeFormValues,
} from "@/features/users/second-factor-code-schema";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

// The field error of a wrong or expired code.
const codeWrongErrorCode = "second_factor_code_wrong";

/** Props of the TotpCodeForm component. */
export type TotpCodeFormProps = {
  /** The id of the code field; its hint and error ids follow from it. */
  fieldId: string;
  /** The text of the submit button. */
  submitText: string;
  /** True while the code is checked; the buttons block. */
  isPending: boolean;
  /**
   * Called with a checked code, and with a function that shows a wrong
   * code at the field and in the error summary.
   */
  onSubmitCode: (code: string, showWrongCode: () => void) => void;
  /** Called by Cancel. */
  onCancelled: () => void;
};

/**
 * The code form. The focus goes to the field when the form opens.
 *
 * @param props - The component props.
 * @param props.fieldId - The id of the code field.
 * @param props.submitText - The text of the submit button.
 * @param props.isPending - True while the code is checked.
 * @param props.onSubmitCode - Called with a checked code.
 * @param props.onCancelled - Called by Cancel.
 * @returns The form with its error summary.
 */
export function TotpCodeForm({
  fieldId,
  submitText,
  isPending,
  onSubmitCode,
  onCancelled,
}: TotpCodeFormProps) {
  const translateProfile = useTranslations("profile");
  const translateCompleteProfile = useTranslations("completeProfile");
  const translateFieldError = useTranslations("fieldErrors");
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);
  const hintId = `${fieldId}-hint`;
  const errorId = `${fieldId}-error`;

  // The field is checked when it loses focus and on submit (UI_DESIGN §11).
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<SecondFactorCodeFormInput, unknown, SecondFactorCodeFormValues>({
    resolver: zodResolver(secondFactorCodeFormSchema),
    defaultValues: { code: "" },
    mode: "onBlur",
    shouldFocusError: false,
  });

  // When the form opens, the focus goes to the code field, once.
  useEffect(() => {
    document.getElementById(fieldId)?.focus();
  }, [fieldId]);

  // After each failed submit, the focus moves to the error summary once it
  // is on the page (the same rule as the other profile forms).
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

  // The codes come from the schema and from a refused code; each one has
  // a text.
  const codeErrorCode = errors.code?.message;
  const codeErrorText =
    codeErrorCode === undefined
      ? undefined
      : translateFieldError(codeErrorCode as FieldErrorMessageKey);

  // Count failed submits, so the effect above moves the focus each time.
  function showErrorSummary() {
    setFailedSubmitCount((previousCount) => previousCount + 1);
  }

  // A refused code goes to the field and the summary.
  function showWrongCode() {
    setError("code", { type: "server", message: codeWrongErrorCode });
    showErrorSummary();
  }

  function sendCode(formValues: SecondFactorCodeFormValues) {
    onSubmitCode(formValues.code, showWrongCode);
  }

  return (
    <div className="flex flex-col gap-4">
      {/* Error summary after a failed submit, with a link to the field
          (UI_DESIGN §11). It can take the focus, but not by Tab. */}
      {failedSubmitCount > 0 && codeErrorText !== undefined && (
        <ErrorSummary
          ref={errorSummaryRef}
          title={translateCompleteProfile("errorSummaryTitle")}
          items={[
            {
              targetId: fieldId,
              text: translateCompleteProfile("errorSummaryItem", {
                fieldLabel: translateProfile("twoFactorCodeLabel"),
                errorText: codeErrorText,
              }),
            },
          ]}
        />
      )}

      <form
        noValidate
        onSubmit={handleSubmit(sendCode, showErrorSummary)}
        className="flex flex-col gap-5"
      >
        <div className="flex flex-col gap-2">
          <Label htmlFor={fieldId}>{translateProfile("twoFactorCodeLabel")}</Label>
          <p id={hintId} className="text-small text-muted-foreground">
            {translateProfile("twoFactorCodeHint")}
          </p>
          <Input
            id={fieldId}
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            aria-invalid={codeErrorText !== undefined ? true : undefined}
            aria-describedby={joinDescriptionIds([
              hintId,
              codeErrorText !== undefined && errorId,
            ])}
            {...register("code")}
          />
          {codeErrorText !== undefined && (
            <p id={errorId} className="text-small text-destructive">
              {codeErrorText}
            </p>
          )}
        </div>

        {/* While the check runs, the submit button shows a spinner and both
            buttons block (UI_DESIGN §11). */}
        <div className="flex flex-col gap-3 md:flex-row">
          <Button
            type="submit"
            isLoading={isPending}
            onMouseDown={keepFieldFocusOnMouseDown}
          >
            {submitText}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={isPending}
            onMouseDown={keepFieldFocusOnMouseDown}
            onClick={onCancelled}
          >
            {translateProfile("cancelButton")}
          </Button>
        </div>
      </form>
    </div>
  );
}
