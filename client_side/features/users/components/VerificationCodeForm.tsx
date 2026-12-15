"use client";

/**
 * The verification code form (SCREENS S-05; PRD A-08): the remembered
 * email or an email field, the 6-digit code, the submit, "Send code
 * again" with a wait time, and the API answers.
 */
import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useMessages, useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useResendVerificationCode } from "@/features/users/hooks/useResendVerificationCode";
import { useVerifyRegistration } from "@/features/users/hooks/useVerifyRegistration";
import {
  forgetRegistrationEmail,
  readRegistrationEmail,
} from "@/features/users/registration-email-store";
import { getVerificationFieldErrors } from "@/features/users/verification-api-errors";
import {
  createVerificationCodeFormSchema,
  type VerificationCodeFieldName,
  type VerificationCodeFormInput,
  type VerificationCodeFormValues,
} from "@/features/users/verification-code-form-schema";
import { useApiErrorText } from "@/lib/api";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

// The field error text for a server code that has no text of its own.
const fallbackFieldErrorMessageKey: FieldErrorMessageKey = "invalid_format";

// The wait time after "Send code again", in seconds.
const defaultResendWaitSeconds = 60;

// Fields in the order of the form; the error summary keeps this order.
const verificationFieldNames: VerificationCodeFieldName[] = ["email", "code"];

// The id of each field's input; labels, hints and errors refer to it.
const fieldIds: Record<VerificationCodeFieldName, string> = {
  email: "verification-email",
  code: "verification-code",
};

// The key of each field's label text in the `verificationCode` messages.
const fieldLabelKeys = {
  email: "emailLabel",
  code: "codeLabel",
} as const satisfies Record<
  VerificationCodeFieldName,
  keyof Messages["verificationCode"]
>;

// An empty form.
const emptyFormValues: VerificationCodeFormInput = { email: "", code: "" };

/** Give the id of a field's error text. */
function getErrorId(fieldName: VerificationCodeFieldName): string {
  return `${fieldIds[fieldName]}-error`;
}

// The id of the code hint.
const codeHintId = `${fieldIds.code}-hint`;

/** Props of {@link VerificationCodeForm}. */
export type VerificationCodeFormProps = {
  /** The wait time after "Send code again"; tests may pass another. */
  resendWaitSeconds?: number;
};

/**
 * The verification code form with the code check, "Send code again" and
 * the success message with the link to the login page.
 *
 * @param props - See {@link VerificationCodeFormProps}.
 * @returns The form, or the success message after the code is confirmed.
 */
export function VerificationCodeForm({
  resendWaitSeconds = defaultResendWaitSeconds,
}: VerificationCodeFormProps) {
  const translateVerification = useTranslations("verificationCode");
  const translateFieldError = useTranslations("fieldErrors");
  const fieldErrorMessages = useMessages().fieldErrors;
  const getApiErrorText = useApiErrorText();
  const verifyRegistration = useVerifyRegistration();
  const resendCode = useResendVerificationCode();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const successAlertRef = useRef<HTMLDivElement>(null);
  // The email is read once: it lives only in memory (MEMORY D-231), so
  // after a reload or a direct visit it is null and the form asks for it.
  const [rememberedEmail] = useState(readRegistrationEmail);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);
  const [secondsUntilResend, setSecondsUntilResend] = useState(0);
  const isEmailNeeded = rememberedEmail === null;

  // Fields are checked when they lose focus and on submit (UI_DESIGN §11).
  const {
    register,
    handleSubmit,
    setError,
    setFocus,
    trigger,
    getValues,
    formState: { errors },
  } = useForm<VerificationCodeFormInput, unknown, VerificationCodeFormValues>({
    resolver: zodResolver(createVerificationCodeFormSchema(isEmailNeeded)),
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

  // After the code is confirmed, the focus moves to the success message,
  // so a screen reader reads it (a success alert has no alert role).
  useEffect(() => {
    if (verifyRegistration.isSuccess) {
      successAlertRef.current?.focus();
    }
  }, [verifyRegistration.isSuccess]);

  // The wait time counts down one second at a time.
  useEffect(() => {
    if (secondsUntilResend <= 0) {
      return;
    }
    const timeoutId = window.setTimeout(() => {
      setSecondsUntilResend((previousSeconds) => previousSeconds - 1);
    }, 1000);
    return () => window.clearTimeout(timeoutId);
  }, [secondsUntilResend]);

  /** Give the text of a field's error, or undefined when it has none. */
  function getFieldErrorText(
    fieldName: VerificationCodeFieldName,
  ): string | undefined {
    // A message is a field error code, from the schema or from the
    // server (see sendVerification).
    const fieldErrorCode = errors[fieldName]?.message;
    if (fieldErrorCode === undefined) {
      return undefined;
    }

    // A server code is used as a key only when it is an own key of the
    // `fieldErrors` texts; a code without a text gets the format text.
    return translateFieldError(
      Object.hasOwn(fieldErrorMessages, fieldErrorCode)
        ? (fieldErrorCode as FieldErrorMessageKey)
        : fallbackFieldErrorMessageKey,
    );
  }

  // Count failed submits, so the effect above moves the focus each time.
  function showErrorSummary() {
    setFailedSubmitCount((previousCount) => previousCount + 1);
  }

  // Send the code. Success forgets the email; field errors from the
  // server go to their fields and the error summary; any other error is
  // shown above the form.
  function sendVerification(formValues: VerificationCodeFormValues) {
    // Only the answer of the newest action is shown.
    resendCode.reset();
    verifyRegistration.mutate(
      { email: rememberedEmail ?? formValues.email, code: formValues.code },
      {
        onSuccess: () => {
          forgetRegistrationEmail();
        },
        onError: (error) => {
          const serverFieldErrors = getVerificationFieldErrors(error);
          if (serverFieldErrors.length === 0) {
            return;
          }
          for (const { fieldName, code } of serverFieldErrors) {
            setError(fieldName, { type: "server", message: code });
          }
          showErrorSummary();
        },
      },
    );
  }

  // Ask for a new code. A typed email is checked first, so nothing is
  // sent for a wrong one; after the answer the button waits.
  async function sendCodeAgain() {
    if (isEmailNeeded && !(await trigger("email"))) {
      setFocus("email");
      return;
    }
    // Only the answer of the newest action is shown.
    verifyRegistration.reset();
    resendCode.mutate(
      { email: rememberedEmail ?? getValues("email").trim() },
      {
        onSuccess: () => {
          setSecondsUntilResend(resendWaitSeconds);
        },
      },
    );
  }

  // After the code is confirmed: only the success message and the link
  // to the login page.
  if (verifyRegistration.isSuccess) {
    return (
      <div className="flex flex-col gap-6">
        <h1 className="text-h1 text-foreground">
          {translateVerification("title")}
        </h1>
        {/* It can take the focus, but not by Tab. */}
        <Alert variant="success" ref={successAlertRef} tabIndex={-1}>
          <AlertTitle>{translateVerification("successTitle")}</AlertTitle>
          <AlertDescription>
            <p>{translateVerification("successText")}</p>
            <Link href="/login">{translateVerification("loginLink")}</Link>
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  // The errors for the summary, in the order of the form.
  const errorSummaryItems = verificationFieldNames.flatMap((fieldName) => {
    const errorText = getFieldErrorText(fieldName);
    return errorText === undefined ? [] : [{ fieldName, errorText }];
  });
  const emailErrorText = getFieldErrorText("email");
  const codeErrorText = getFieldErrorText("code");

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-h1 text-foreground">
        {translateVerification("title")}
      </h1>

      {/* Error summary after a failed submit, with a link to each field
          (UI_DESIGN §11). It can take the focus, but not by Tab. */}
      {failedSubmitCount > 0 && errorSummaryItems.length > 0 && (
        <Alert variant="error" ref={errorSummaryRef} tabIndex={-1}>
          <AlertTitle>{translateVerification("errorSummaryTitle")}</AlertTitle>
          <AlertDescription>
            <ul className="list-disc pl-5">
              {errorSummaryItems.map(({ fieldName, errorText }) => (
                <li key={fieldName}>
                  <a href={`#${fieldIds[fieldName]}`}>
                    {translateVerification("errorSummaryItem", {
                      fieldLabel: translateVerification(
                        fieldLabelKeys[fieldName],
                      ),
                      errorText,
                    })}
                  </a>
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      {/* Every other error of the code check shows the text for its code
          (RULES §5); field errors are shown at their fields. */}
      {verifyRegistration.isError &&
        getVerificationFieldErrors(verifyRegistration.error).length === 0 && (
          <Alert variant="error">
            <AlertTitle>{translateVerification("apiErrorTitle")}</AlertTitle>
            <AlertDescription>
              {getApiErrorText(verifyRegistration.error)}
            </AlertDescription>
          </Alert>
        )}

      <p className="text-body text-foreground">
        {isEmailNeeded
          ? translateVerification("emailNeededText")
          : translateVerification("sentToText", { email: rememberedEmail })}
      </p>

      <form
        noValidate
        onSubmit={handleSubmit(sendVerification, showErrorSummary)}
        className="flex flex-col gap-5"
      >
        {/* Only after a reload or a direct visit (SCREENS S-05). */}
        {isEmailNeeded && (
          <div className="flex flex-col gap-2">
            <Label htmlFor={fieldIds.email}>
              {translateVerification("emailLabel")}
            </Label>
            <Input
              id={fieldIds.email}
              type="email"
              autoComplete="email"
              aria-invalid={emailErrorText !== undefined ? true : undefined}
              aria-describedby={
                emailErrorText !== undefined ? getErrorId("email") : undefined
              }
              {...register("email")}
            />
            {emailErrorText !== undefined && (
              <p id={getErrorId("email")} className="text-small text-destructive">
                {emailErrorText}
              </p>
            )}
          </div>
        )}

        {/* One field for the whole code: numbers on phones, the code
            from the email can be filled in or pasted at once. */}
        <div className="flex flex-col gap-2">
          <Label htmlFor={fieldIds.code}>
            {translateVerification("codeLabel")}
          </Label>
          <p id={codeHintId} className="text-small text-muted-foreground">
            {translateVerification("codeHint")}
          </p>
          <Input
            id={fieldIds.code}
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            aria-invalid={codeErrorText !== undefined ? true : undefined}
            aria-describedby={
              codeErrorText !== undefined
                ? `${codeHintId} ${getErrorId("code")}`
                : codeHintId
            }
            {...register("code")}
          />
          {codeErrorText !== undefined && (
            <p id={getErrorId("code")} className="text-small text-destructive">
              {codeErrorText}
            </p>
          )}
        </div>

        {/* While the request runs, the button shows a spinner and blocks
            a second submit (UI_DESIGN §11). */}
        <Button
          type="submit"
          className="w-full"
          isLoading={verifyRegistration.isPending}
        >
          {translateVerification("submit")}
        </Button>
      </form>

      <div className="flex flex-col gap-3">
        {/* After use the button waits and shows the seconds left. */}
        <Button
          type="button"
          variant="secondary"
          className="self-start"
          disabled={secondsUntilResend > 0}
          isLoading={resendCode.isPending}
          onClick={() => void sendCodeAgain()}
        >
          {secondsUntilResend > 0
            ? translateVerification("resendCountdown", {
                seconds: secondsUntilResend,
              })
            : translateVerification("resendButton")}
        </Button>

        {/* A neutral notice: it never shows whether an account exists. */}
        <div role="status">
          {resendCode.isSuccess && (
            <p className="text-small text-foreground">
              {translateVerification("resendNoticeText")}
            </p>
          )}
        </div>

        {resendCode.isError && (
          <Alert variant="error">
            <AlertTitle>{translateVerification("apiErrorTitle")}</AlertTitle>
            <AlertDescription>
              {getApiErrorText(resendCode.error)}
            </AlertDescription>
          </Alert>
        )}
      </div>
    </div>
  );
}
