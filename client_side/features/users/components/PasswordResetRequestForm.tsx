"use client";

/**
 * The request form of the password reset (SCREENS S-06; PRD A-02): the
 * email, the submit, and one neutral notice that never shows whether an
 * account exists (SECURITY §4.1).
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, linkClassName } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useRequestPasswordReset } from "@/features/users/hooks/useRequestPasswordReset";
import {
  passwordResetRequestFormSchema,
  type PasswordResetRequestFormInput,
  type PasswordResetRequestFormValues,
} from "@/features/users/password-reset-form-schemas";
import { useApiErrorText } from "@/lib/api";
import { cn } from "@/lib/class-name-merge";
import { keepFieldFocusOnMouseDown } from "@/lib/form-fields";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

// The id of the email input; its label and error refer to it.
const emailFieldId = "password-reset-email";

// The id of the email error text.
const emailErrorId = `${emailFieldId}-error`;

// An empty form.
const emptyFormValues: PasswordResetRequestFormInput = { email: "" };

/** Props of {@link PasswordResetRequestForm}. */
export type PasswordResetRequestFormProps = {
  /**
   * The alert of a link that does not work or is too old; it shows first
   * in the alert group, also above the notice after the request.
   */
  linkProblemAlert?: ReactNode;
};

/**
 * The request form. After the answer it shows only the neutral notice
 * and the link to the login page.
 *
 * @param props - See {@link PasswordResetRequestFormProps}.
 * @returns The form, or the notice after the request was sent.
 */
export function PasswordResetRequestForm({
  linkProblemAlert,
}: PasswordResetRequestFormProps) {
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

  // The link back to the login page in a 13px paragraph: the shared link
  // look, at least 44 × 44px on touch screens (S-06 v1.1 design.html
  // `link-accent tap-target`).
  const backToLoginParagraph = (
    <p className="text-small">
      <Link
        href="/login"
        className={cn("tap-target pointer-coarse:min-w-11", linkClassName)}
      >
        {translatePasswordReset("backToLoginLink")}
      </Link>
    </p>
  );

  // After the answer: the same notice for every email.
  if (requestPasswordReset.isSuccess) {
    return (
      // 20px between the alerts and the link, 16px between the alerts
      // (S-06 v1.1 design.html).
      <div className="flex flex-col gap-5">
        <div className="flex flex-col gap-4">
          {linkProblemAlert}
          {/* A status that takes the focus, but not by Tab (design team
              answer G2 for S-06 v1.1 and v1.2). */}
          <Alert
            variant="info"
            role="status"
            ref={requestSentAlertRef}
            tabIndex={-1}
          >
            <AlertTitle>{translatePasswordReset("requestSentTitle")}</AlertTitle>
            <AlertDescription>
              {translatePasswordReset("requestSentText")}
            </AlertDescription>
          </Alert>
        </div>
        {backToLoginParagraph}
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
    // 20px between the alerts, the text, the form and the link (S-06 v1.1
    // design.html).
    <div className="flex flex-col gap-5">
      {/* The link alert, the error summary and the API error, when shown:
          one group, 16px apart; it takes no space without them
          (design.html `grid gap-4`). */}
      <div className="flex flex-col gap-4 empty:hidden">
        {linkProblemAlert}

        {/* Error summary after a failed submit, with a link to the field
            (UI_DESIGN §11). It can take the focus, but not by Tab. */}
        {failedSubmitCount > 0 && emailErrorText !== undefined && (
          <ErrorSummary
            ref={errorSummaryRef}
            title={translatePasswordReset("errorSummaryTitle")}
            items={[
              {
                targetId: emailFieldId,
                text: translatePasswordReset("errorSummaryItem", {
                  fieldLabel: translatePasswordReset("emailLabel"),
                  errorText: emailErrorText,
                }),
              },
            ]}
          />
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
      </div>

      {/* `text-body` in --muted-foreground (spec.md §2 step 1). */}
      <p className="text-body text-muted-foreground">
        {translatePasswordReset("requestText")}
      </p>

      {/* 16px between the fields, 4px more above the button
          (design.html `grid gap-4`, `pt-1`). */}
      <form
        noValidate
        onSubmit={handleSubmit(sendPasswordResetRequest, showErrorSummary)}
        className="flex flex-col gap-4"
      >
        <Field>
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
          <FieldMessages errorId={emailErrorId} errorText={emailErrorText} />
        </Field>

        {/* While the request runs, the button shows a spinner and blocks
            a second submit (UI_DESIGN §11). The light sweep runs once
            (MEMORY D-315 P5, as D-312 P4); the arrow after the text gives
            way to the spinner, which stays after the text (MEMORY
            D-247). */}
        <div className="pt-1">
          <Button
            type="submit"
            size="lg"
            className="btn-sweep w-full"
            isLoading={requestPasswordReset.isPending}
            onMouseDown={keepFieldFocusOnMouseDown}
          >
            {translatePasswordReset("requestSubmit")}
            {!requestPasswordReset.isPending && (
              <ArrowRight aria-hidden="true" data-icon="inline-end" />
            )}
          </Button>
        </div>
      </form>

      {backToLoginParagraph}
    </div>
  );
}
