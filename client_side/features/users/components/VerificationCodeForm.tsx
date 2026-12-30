"use client";

/**
 * The verification code form (SCREENS S-05; PRD A-08): the remembered
 * email or an email field, the 6-digit code, the submit, "Send code
 * again" with a wait time, and the API answers.
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowRight, Info } from "lucide-react";
import Link from "next/link";
import { useMessages, useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, linkClassName } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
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
import { splitTitleAtLastWord } from "@/lib/accent-text-split";
import { useApiErrorText } from "@/lib/api";
import { cn } from "@/lib/class-name-merge";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";
import { useClearSecretsOnLeave } from "@/lib/useClearSecretsOnLeave";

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
    setValue,
    formState: { errors },
  } = useForm<VerificationCodeFormInput, unknown, VerificationCodeFormValues>({
    resolver: zodResolver(createVerificationCodeFormSchema(isEmailNeeded)),
    defaultValues: emptyFormValues,
    mode: "onBlur",
    shouldFocusError: false,
  });
  useClearSecretsOnLeave(() => setValue("code", ""), verifyRegistration);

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
          // The waiting button is disabled and would lose the focus, so
          // the code field takes it; the status region announces the new
          // code (DESIGN_HANDOFF §5 "Rules to come"; S-05 v1.1 spec.md §3).
          setFocus("code");
        },
      },
    );
  }

  // The last word of the title is the accent word (DESIGN_HANDOFF §5).
  const titleParts = splitTitleAtLastWord(translateVerification("title"));
  const titleHeading = (
    <h1 className="text-h1 text-foreground">
      {titleParts.leadText}
      {titleParts.accentText !== null && (
        <em className="accent-word">{titleParts.accentText}</em>
      )}
    </h1>
  );

  // After the code is confirmed: only the success message and the link
  // to the login page.
  if (verifyRegistration.isSuccess) {
    return (
      // 20px between the title and the alert (S-05 v1.1 design.html).
      <div className="flex flex-col gap-5">
        {titleHeading}
        {/* A status that takes the focus, but not by Tab (S-05 v1.2
            spec.md §3). */}
        <Alert
          variant="success"
          role="status"
          ref={successAlertRef}
          tabIndex={-1}
        >
          <AlertTitle>{translateVerification("successTitle")}</AlertTitle>
          <AlertDescription>
            <p>{translateVerification("successText")}</p>
            {/* The shared link look, at least 44 × 44px on touch screens
                (S-05 v1.1 design.html `link-accent tap-target`). */}
            <Link
              href="/login"
              className={cn("tap-target pointer-coarse:min-w-11", linkClassName)}
            >
              {translateVerification("loginLink")}
            </Link>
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
    // The blocks of the card are 20px apart as margins, not as a gap, so
    // the empty status region adds no space (S-05 v1.1 design.html;
    // MEMORY D-314 P1 B).
    <div className="flex flex-col">
      {titleHeading}

      {/* The email is set apart in --foreground, weight 500 (spec.md §2);
          the rich tag keeps one text key (MEMORY D-314 P2). */}
      <p className="mt-5 text-body text-muted-foreground">
        {isEmailNeeded
          ? translateVerification("emailNeededText")
          : translateVerification.rich("sentToText", {
              email: rememberedEmail,
              emailAddress: (chunks) => (
                <strong className="font-medium text-foreground">{chunks}</strong>
              ),
            })}
      </p>

      {/* The error summary, the alerts and the note, when shown: 20px under
          the lead text and 16px apart. Without them the group takes no
          space, although the status region is always in it. */}
      <div className="flex flex-col has-[>:not(:empty)]:mt-5 [&>:not(:empty)~:not(:empty)]:mt-4">
        {/* Error summary after a failed submit, with a link to each field
            (UI_DESIGN §11). It can take the focus, but not by Tab. */}
        {failedSubmitCount > 0 && errorSummaryItems.length > 0 && (
          <ErrorSummary
            ref={errorSummaryRef}
            title={translateVerification("errorSummaryTitle")}
            items={errorSummaryItems.map(({ fieldName, errorText }) => ({
              targetId: fieldIds[fieldName],
              text: translateVerification("errorSummaryItem", {
                fieldLabel: translateVerification(fieldLabelKeys[fieldName]),
                errorText,
              }),
            }))}
          />
        )}

        {/* Every other error of the code check shows the text for its
            code (RULES §5); field errors are shown at their fields. */}
        {verifyRegistration.isError &&
          getVerificationFieldErrors(verifyRegistration.error).length ===
            0 && (
            <Alert variant="error">
              <AlertTitle>{translateVerification("apiErrorTitle")}</AlertTitle>
              <AlertDescription>
                {getApiErrorText(verifyRegistration.error)}
              </AlertDescription>
            </Alert>
          )}

        {resendCode.isError && (
          <Alert variant="error">
            <AlertTitle>{translateVerification("apiErrorTitle")}</AlertTitle>
            <AlertDescription>
              {getApiErrorText(resendCode.error)}
            </AlertDescription>
          </Alert>
        )}

        {/* A neutral notice: it never shows whether an account exists. The
            region is always in the page, so a screen reader announces the
            text when it is set. The note: --foreground at 5 % with a 1px
            --border ring, an info icon and 13px --muted-foreground text
            (S-05 v1.1 design.html `note-neutral`). */}
        <div role="status">
          {resendCode.isSuccess && (
            <div className="flex gap-2.5 rounded-alert bg-[color-mix(in_srgb,var(--foreground)_5%,transparent)] px-3.5 py-3 shadow-[inset_0_0_0_1px_var(--border)]">
              <Info
                aria-hidden="true"
                className="mt-px size-4 shrink-0 text-muted-foreground"
              />
              <p className="text-small text-muted-foreground">
                {translateVerification("resendNoticeText")}
              </p>
            </div>
          )}
        </div>
      </div>

      <form
        noValidate
        onSubmit={handleSubmit(sendVerification, showErrorSummary)}
        className="mt-5 flex flex-col gap-4"
      >
        {/* Only after a reload or a direct visit (SCREENS S-05). */}
        {isEmailNeeded && (
          <Field>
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
            <FieldMessages
              errorId={getErrorId("email")}
              errorText={emailErrorText}
            />
          </Field>
        )}

        {/* One field for the whole code: numbers on phones, the code
            from the email can be filled in or pasted at once. */}
        <Field>
          <Label htmlFor={fieldIds.code}>
            {translateVerification("codeLabel")}
          </Label>
          {/* At most 200px wide, Geist Mono 18px at every width (Input
              sets 14px from 768px), 0.4 em letter spacing, weight 400
              (Geist Mono has no 300; Input sets 300) (S-05 v1.2 spec.md
              §2, design.html `code-field`, `code-input`). */}
          <Input
            id={fieldIds.code}
            type="text"
            inputMode="numeric"
            pattern="[0-9]*"
            autoComplete="one-time-code"
            maxLength={6}
            className="max-w-[200px] font-mono text-[18px] font-normal tracking-[0.4em] md:text-[18px]"
            aria-invalid={codeErrorText !== undefined ? true : undefined}
            // The error first, then the hint: the order the messages show in.
            aria-describedby={joinDescriptionIds([
              codeErrorText !== undefined && getErrorId("code"),
              codeHintId,
            ])}
            {...register("code")}
          />
          <FieldMessages
            errorId={getErrorId("code")}
            errorText={codeErrorText}
            hintId={codeHintId}
            hintText={translateVerification("codeHint")}
          />
        </Field>

        {/* The two buttons, stacked, full width and 10px apart, 4px more
            under the code field (S-05 v1.1 design.html). */}
        <div className="flex flex-col gap-2.5 pt-1">
          {/* While the request runs, the button shows a spinner and blocks
              a second submit (UI_DESIGN §11). The arrow after the text
              gives way to the spinner, which stays after the text (MEMORY
              D-247). */}
          <Button
            type="submit"
            size="lg"
            className="btn-sweep w-full"
            isLoading={verifyRegistration.isPending}
            onMouseDown={keepFieldFocusOnMouseDown}
          >
            {translateVerification("submit")}
            {!verifyRegistration.isPending && (
              <ArrowRight aria-hidden="true" data-icon="inline-end" />
            )}
          </Button>

          {/* After use the button waits and shows the seconds left. While
              it waits, its text keeps --subtle-foreground (S-05 v1.1
              spec.md §2), not the --disabled-foreground of a disabled
              secondary button: the page file wins (MEMORY D-305 Q9). The
              seconds are tabular numbers, in English Geist Mono 13px
              (design.html `countdown`). */}
          <Button
            type="button"
            variant="secondary"
            className="w-full data-disabled:not-aria-busy:text-subtle-foreground"
            disabled={secondsUntilResend > 0}
            isLoading={resendCode.isPending}
            onClick={() => void sendCodeAgain()}
          >
            {secondsUntilResend > 0 ? (
              <span className="tabular-nums [&:lang(en)]:font-mono [&:lang(en)]:text-[13px]">
                {translateVerification("resendCountdown", {
                  seconds: secondsUntilResend,
                })}
              </span>
            ) : (
              translateVerification("resendButton")
            )}
          </Button>
        </div>
      </form>
    </div>
  );
}
