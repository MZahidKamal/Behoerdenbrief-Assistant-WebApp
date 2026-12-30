"use client";

/**
 * The code form of the 2FA settings (SCREENS S-13; PRD A-03; MEMORY
 * D-292): the error summary, a text, one field for the 6-digit code from
 * the authenticator app, a submit button and Cancel. The setup adds the
 * QR code beside the form and the setup key before the code field.
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";

import { Button } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages, FieldRow } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  secondFactorCodeFormSchema,
  type SecondFactorCodeFormInput,
  type SecondFactorCodeFormValues,
} from "@/features/users/second-factor-code-schema";
import { cn } from "@/lib/class-name-merge";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";
import { useClearSecretsOnLeave } from "@/lib/useClearSecretsOnLeave";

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
  /** The text over the form; the error summary stands above it. */
  introduction: ReactNode;
  /** Content beside the form, such as the QR code of the setup. */
  sideContent?: ReactNode;
  /** A field before the code field, as a `Field` of a `FieldRow`. */
  leadingField?: ReactNode;
  /** True for a filled red submit button (it removes something). */
  isDestructive?: boolean;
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
 * @param props.introduction - The text over the form.
 * @param props.sideContent - Content beside the form.
 * @param props.leadingField - A field before the code field.
 * @param props.isDestructive - True for a filled red submit button.
 * @param props.isPending - True while the code is checked.
 * @param props.onSubmitCode - Called with a checked code.
 * @param props.onCancelled - Called by Cancel.
 * @returns The form with its error summary.
 */
export function TotpCodeForm({
  fieldId,
  submitText,
  introduction,
  sideContent,
  leadingField,
  isDestructive = false,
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
    setValue,
    formState: { errors },
  } = useForm<SecondFactorCodeFormInput, unknown, SecondFactorCodeFormValues>({
    resolver: zodResolver(secondFactorCodeFormSchema),
    defaultValues: { code: "" },
    mode: "onBlur",
    shouldFocusError: false,
  });
  const [hasSentCode, setHasSentCode] = useState(false);
  useClearSecretsOnLeave(() => setValue("code", ""), { isIdle: !hasSentCode });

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
    setHasSentCode(true);
    onSubmitCode(formValues.code, showWrongCode);
  }

  const hasLeadingField = leadingField !== undefined;
  const codeField = (
    <Field
      isInFieldRow={hasLeadingField}
      className={cn(hasLeadingField && "md:pb-4 lg:pb-5")}
    >
      <Label htmlFor={fieldId}>{translateProfile("twoFactorCodeLabel")}</Label>
      <Input
        id={fieldId}
        type="text"
        inputMode="numeric"
        autoComplete="one-time-code"
        maxLength={6}
        className="max-w-[200px] font-mono text-[18px] font-normal tracking-[0.4em] md:text-[18px]"
        aria-invalid={codeErrorText !== undefined ? true : undefined}
        // The error first, then the hint: the order they show in.
        aria-describedby={joinDescriptionIds([
          codeErrorText !== undefined && errorId,
          hintId,
        ])}
        {...register("code")}
      />
      <FieldMessages
        errorId={errorId}
        errorText={codeErrorText}
        hintId={hintId}
        hintText={translateProfile("twoFactorCodeHint")}
      />
    </Field>
  );
  const codeForm = (
    <form
      noValidate
      onSubmit={handleSubmit(sendCode, showErrorSummary)}
      className={cn(
        "@container grid w-full min-w-0 content-start gap-4",
        // From 768px the fields of the row bring the space under them.
        hasLeadingField && "md:gap-0",
      )}
    >
      {hasLeadingField ? (
        // Side by side only in a form of at least 416px: in the narrow
        // profile column a code of six digits would be cut.
        <FieldRow className="lg:gap-x-6 lg:@min-[416px]:grid-cols-2">
          {leadingField}
          {codeField}
        </FieldRow>
      ) : (
        codeField
      )}

      {/* While the check runs, the submit button shows a spinner and both
          buttons block (UI_DESIGN §11). */}
      <div className="flex flex-col gap-2.5 pt-1 md:flex-row md:items-center">
        <Button
          type="submit"
          variant={isDestructive ? "destructive-filled" : "default"}
          className={cn(!isDestructive && "btn-sweep")}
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
  );

  return (
    <div className="grid min-w-0 gap-5">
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

      {introduction}

      {/* The QR code above the form, beside it from 768px (S-13 v2.3
          design.html `setup-grid`). */}
      {sideContent === undefined ? (
        codeForm
      ) : (
        <div className="grid justify-items-start gap-6 md:grid-cols-[auto_minmax(0,1fr)] md:items-start md:justify-items-stretch md:gap-8 lg:gap-10">
          {sideContent}
          {codeForm}
        </div>
      )}
    </div>
  );
}
