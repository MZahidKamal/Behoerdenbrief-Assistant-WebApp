"use client";

/**
 * The request form of the password reset (SCREENS S-06; PRD A-02): the
 * email, the submit, and one neutral notice that never shows whether an
 * account exists (SECURITY §4.1).
 */
import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useRequestPasswordReset } from "@/features/users/hooks/useRequestPasswordReset";
import {
  passwordResetRequestFormSchema,
  type PasswordResetRequestFormInput,
  type PasswordResetRequestFormValues,
} from "@/features/users/password-reset-form-schemas";
import { useApiErrorText } from "@/lib/api";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

// The id of the email input; its label and error refer to it.
const emailFieldId = "password-reset-email";

// The id of the email error text.
const emailErrorId = `${emailFieldId}-error`;

// An empty form.
const emptyFormValues: PasswordResetRequestFormInput = { email: "" };

/**
 * The request form. After the answer it shows only the neutral notice
 * and the link to the login page.
 *
 * @returns The form, or the notice after the request was sent.
 */
export function PasswordResetRequestForm() {
  const translatePasswordReset = useTranslations("passwordReset");
  const translateFieldError = useTranslations("fieldErrors");
  const getApiErrorText = useApiErrorText();
  const requestPasswordReset = useRequestPasswordReset();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const requestSentAlertRef = useRef<HTMLDivElement>(null);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);

  // The field is checked when it loses focus and on submit (UI_DESIGN §11).
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<
    PasswordResetRequestFormInput,
    unknown,
    PasswordResetRequestFormValues
  >({
    resolver: zodResolver(passwordResetRequestFormSchema),
    defaultValues: emptyFormValues,
    mode: "onBlur",
    shouldFocusError: false,
  });

  // After each failed submit, the focus moves to the error summary once it
  // is on the page. react-hook-form sends the errors to React after
  // onInvalid, so the summary can appear one render later; the effect runs
  // after every render, and moves the focus only once per failed submit.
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

  // The notice takes the focus, so a screen reader reads it (an info
  // alert has no alert role).
  useEffect(() => {
    if (requestPasswordReset.isSuccess) {
      requestSentAlertRef.current?.focus();
    }
  }, [requestPasswordReset.isSuccess]);

  // Count failed submits, so the effect above moves the focus each time.
  function showErrorSummary() {
    setFailedSubmitCount((previousCount) => previousCount + 1);
  }

  // Send the trimmed email (the schema trims it).
  function sendPasswordResetRequest(formValues: PasswordResetRequestFormValues) {
    requestPasswordReset.mutate({ email: formValues.email });
  }

  // After the answer: the same notice for every email.
  if (requestPasswordReset.isSuccess) {
    return (
      <div className="flex flex-col gap-4">
        {/* It can take the focus, but not by Tab. */}
        <Alert variant="info" ref={requestSentAlertRef} tabIndex={-1}>
          <AlertTitle>{translatePasswordReset("requestSentTitle")}</AlertTitle>
          <AlertDescription>
            {translatePasswordReset("requestSentText")}
          </AlertDescription>
        </Alert>
        <Link href="/login" className="text-small">
          {translatePasswordReset("backToLoginLink")}
        </Link>
      </div>
    );
  }

  // The codes come only from passwordResetRequestFormSchema, and each one
  // has a text.
  const emailErrorCode = errors.email?.message;
  const emailErrorText =
    emailErrorCode === undefined
      ? undefined
      : translateFieldError(emailErrorCode as FieldErrorMessageKey);

  return (
    <div className="flex flex-col gap-6">
      {/* Error summary after a failed submit, with a link to the field
          (UI_DESIGN §11). It can take the focus, but not by Tab. */}
      {failedSubmitCount > 0 && emailErrorText !== undefined && (
        <Alert variant="error" ref={errorSummaryRef} tabIndex={-1}>
          <AlertTitle>{translatePasswordReset("errorSummaryTitle")}</AlertTitle>
          <AlertDescription>
            <ul className="list-disc pl-5">
              <li>
                <a href={`#${emailFieldId}`}>
                  {translatePasswordReset("errorSummaryItem", {
                    fieldLabel: translatePasswordReset("emailLabel"),
                    errorText: emailErrorText,
                  })}
                </a>
              </li>
            </ul>
          </AlertDescription>
        </Alert>
      )}

      {/* Every API error shows the text for its code (RULES §5). */}
      {requestPasswordReset.isError && (
        <Alert variant="error">
          <AlertTitle>{translatePasswordReset("apiErrorTitle")}</AlertTitle>
          <AlertDescription>
            {getApiErrorText(requestPasswordReset.error)}
          </AlertDescription>
        </Alert>
      )}

      <p className="text-body text-foreground">
        {translatePasswordReset("requestText")}
      </p>

      <form
        noValidate
        onSubmit={handleSubmit(sendPasswordResetRequest, showErrorSummary)}
        className="flex flex-col gap-5"
      >
        <div className="flex flex-col gap-2">
          <Label htmlFor={emailFieldId}>
            {translatePasswordReset("emailLabel")}
          </Label>
          <Input
            id={emailFieldId}
            type="email"
            autoComplete="email"
            aria-invalid={emailErrorText !== undefined ? true : undefined}
            aria-describedby={
              emailErrorText !== undefined ? emailErrorId : undefined
            }
            {...register("email")}
          />
          {emailErrorText !== undefined && (
            <p id={emailErrorId} className="text-small text-destructive">
              {emailErrorText}
            </p>
          )}
        </div>

        {/* While the request runs, the button shows a spinner and blocks
            a second submit (UI_DESIGN §11). */}
        <Button
          type="submit"
          className="w-full"
          isLoading={requestPasswordReset.isPending}
        >
          {translatePasswordReset("requestSubmit")}
        </Button>
      </form>

      <Link href="/login" className="text-small">
        {translatePasswordReset("backToLoginLink")}
      </Link>
    </div>
  );
}
