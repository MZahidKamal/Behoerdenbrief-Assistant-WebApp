"use client";

/**
 * The new-password form of the password reset (SCREENS S-06; PRD A-02):
 * the new password and its repeat, each with its own show/hide button.
 * The password goes to the backend (`POST /me/password`), never to
 * Supabase Auth in the browser (API_DESIGN §2.1, MEMORY D-170).
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowRight, Eye, EyeOff } from "lucide-react";
import { useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useSetNewPassword } from "@/features/users/hooks/useSetNewPassword";
import { RecoveryLinkFailedError } from "@/features/users/password-reset-errors";
import {
  newPasswordFormSchema,
  type NewPasswordFieldName,
  type NewPasswordFormInput,
  type NewPasswordFormValues,
} from "@/features/users/password-reset-form-schemas";
import { ApiError, useApiErrorText } from "@/lib/api";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";
import { useClearSecretsOnLeave } from "@/lib/useClearSecretsOnLeave";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

/** Why the user needs a new reset link. */
export type NewLinkReason = "link_too_old" | "invalid_link";

// The API code when the reset link was opened more than 5 minutes ago
// (API_DESIGN §2.4).
const recentLoginRequiredErrorCode = "recent_login_required";

// The API code of a leaked or refused password; shown at the field.
const passwordRejectedErrorCode = "password_rejected";

// Fields in the order of the form; the error summary keeps this order.
const newPasswordFieldNames: NewPasswordFieldName[] = [
  "password",
  "passwordRepeat",
];

// The id of each field's input; labels, hints and errors refer to it.
const fieldIds: Record<NewPasswordFieldName, string> = {
  password: "new-password",
  passwordRepeat: "new-password-repeat",
};

// The key of each field's label text in the `passwordReset` messages.
const fieldLabelKeys = {
  password: "newPasswordLabel",
  passwordRepeat: "passwordRepeatLabel",
} as const satisfies Record<NewPasswordFieldName, keyof Messages["passwordReset"]>;

// The id of the password hint.
const passwordHintId = `${fieldIds.password}-hint`;

// An empty form.
const emptyFormValues: NewPasswordFormInput = {
  password: "",
  passwordRepeat: "",
};

/** Give the id of a field's error text. */
function getErrorId(fieldName: NewPasswordFieldName): string {
  return `${fieldIds[fieldName]}-error`;
}

/** Check whether an error is a refused password from the API. */
function isPasswordRejectedError(error: Error): boolean {
  return (
    error instanceof ApiError && error.code === passwordRejectedErrorCode
  );
}

/** Props of {@link NewPasswordForm}. */
export type NewPasswordFormProps = {
  /** Called when the link is too old or the session is missing. */
  onNewLinkNeeded: (newLinkReason: NewLinkReason) => void;
  /** True moves the focus to the first field when the form opens. */
  isFocusedWhenShown?: boolean;
};

/**
 * The new-password form. After the password is set, the hook logs out,
 * and ExpiredSessionHandler opens the login page.
 *
 * @param props - See {@link NewPasswordFormProps}.
 * @returns The form with its messages.
 */
export function NewPasswordForm({
  onNewLinkNeeded,
  isFocusedWhenShown = false,
}: NewPasswordFormProps) {
  const translatePasswordReset = useTranslations("passwordReset");
  const translateFieldError = useTranslations("fieldErrors");
  const getApiErrorText = useApiErrorText();
  const setNewPassword = useSetNewPassword();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);
  const [isPasswordVisible, setIsPasswordVisible] = useState(false);
  const [isPasswordRepeatVisible, setIsPasswordRepeatVisible] =
    useState(false);

  // Fields are checked when they lose focus and on submit (UI_DESIGN §11).
  const {
    register,
    handleSubmit,
    setError,
    reset,
    formState: { errors },
  } = useForm<NewPasswordFormInput, unknown, NewPasswordFormValues>({
    resolver: zodResolver(newPasswordFormSchema),
    defaultValues: emptyFormValues,
    mode: "onBlur",
    shouldFocusError: false,
  });
  // Both fields are secrets.
  useClearSecretsOnLeave(reset, setNewPassword);

  // After the 2FA code step, whose field is gone, the focus goes to the
  // first field, once (UI_DESIGN §11).
  useEffect(() => {
    if (isFocusedWhenShown) {
      document.getElementById(fieldIds.password)?.focus();
    }
  }, [isFocusedWhenShown]);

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

  /** Give the text of a field's error, or undefined when it has none. */
  function getFieldErrorText(
    fieldName: NewPasswordFieldName,
  ): string | undefined {
    const fieldErrorCode = errors[fieldName]?.message;
    if (fieldErrorCode === undefined) {
      return undefined;
    }
    // The codes come from newPasswordFormSchema and from
    // sendNewPassword (`password_rejected`); each one has a text.
    return translateFieldError(fieldErrorCode as FieldErrorMessageKey);
  }

  // Count failed submits, so the effect above moves the focus each time.
  function showErrorSummary() {
    setFailedSubmitCount((previousCount) => previousCount + 1);
  }

  // Send the new password. A refused password goes to its field; a link
  // that is too old or a missing session leads to a new link.
  function sendNewPassword(formValues: NewPasswordFormValues) {
    setNewPassword.mutate(
      { password: formValues.password },
      {
        onError: (error) => {
          if (
            error instanceof ApiError &&
            error.code === recentLoginRequiredErrorCode
          ) {
            onNewLinkNeeded("link_too_old");
            return;
          }
          if (error instanceof RecoveryLinkFailedError) {
            onNewLinkNeeded("invalid_link");
            return;
          }
          if (isPasswordRejectedError(error)) {
            setError("password", {
              type: "server",
              message: passwordRejectedErrorCode,
            });
            showErrorSummary();
          }
        },
      },
    );
  }

  // The errors for the summary, in the order of the form.
  const errorSummaryItems = newPasswordFieldNames.flatMap((fieldName) => {
    const errorText = getFieldErrorText(fieldName);
    return errorText === undefined ? [] : [{ fieldName, errorText }];
  });
  const passwordErrorText = getFieldErrorText("password");
  const passwordRepeatErrorText = getFieldErrorText("passwordRepeat");

  return (
    // 20px between the alerts and the form (S-06 v1.1 design.html).
    <div className="flex flex-col gap-5">
      {/* The error summary and the API error, when shown: one group, 16px
          apart; it takes no space without them (design.html `grid gap-4`). */}
      <div className="flex flex-col gap-4 empty:hidden">
        {/* Error summary after a failed submit, with a link to each field
            (UI_DESIGN §11). It can take the focus, but not by Tab. */}
        {failedSubmitCount > 0 && errorSummaryItems.length > 0 && (
          <ErrorSummary
            ref={errorSummaryRef}
            title={translatePasswordReset("errorSummaryTitle")}
            items={errorSummaryItems.map(({ fieldName, errorText }) => ({
              targetId: fieldIds[fieldName],
              text: translatePasswordReset("errorSummaryItem", {
                fieldLabel: translatePasswordReset(fieldLabelKeys[fieldName]),
                errorText,
              }),
            }))}
          />
        )}

        {/* Every other API error shows the text for its code (RULES §5). */}
        {setNewPassword.isError &&
          !isPasswordRejectedError(setNewPassword.error) && (
            <Alert variant="error">
              <AlertTitle>{translatePasswordReset("apiErrorTitle")}</AlertTitle>
              <AlertDescription>
                {getApiErrorText(setNewPassword.error)}
              </AlertDescription>
            </Alert>
          )}
      </div>

      {/* 16px between the fields, 4px more above the button
          (design.html `grid gap-4`, `pt-1`). */}
      <form
        noValidate
        onSubmit={handleSubmit(sendNewPassword, showErrorSummary)}
        className="flex flex-col gap-4"
      >
        <Field>
          <Label htmlFor={fieldIds.password}>
            {translatePasswordReset("newPasswordLabel")}
          </Label>
          {/* The button shows or hides the password (UI_DESIGN §11). */}
          <div className="relative">
            <Input
              id={fieldIds.password}
              type={isPasswordVisible ? "text" : "password"}
              autoComplete="new-password"
              className="pr-12"
              aria-invalid={passwordErrorText !== undefined ? true : undefined}
              // The error first, then the hint: the order they show in.
              aria-describedby={joinDescriptionIds([
                passwordErrorText !== undefined && getErrorId("password"),
                passwordHintId,
              ])}
              {...register("password")}
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              // 32px, 44px on touch screens; it names its input, and its
              // label says the action, so there is no aria-pressed (S-06
              // v1.1 spec.md §2; MEMORY D-312 P3 and P5, D-315 P3 and the
              // design team answer G1).
              className="absolute inset-y-0 right-2 my-auto size-8 pointer-coarse:right-0 pointer-coarse:size-11"
              aria-controls={fieldIds.password}
              aria-label={
                isPasswordVisible
                  ? translatePasswordReset("hideNewPassword")
                  : translatePasswordReset("showNewPassword")
              }
              onClick={() => setIsPasswordVisible((wasVisible) => !wasVisible)}
            >
              {isPasswordVisible ? (
                <EyeOff aria-hidden="true" />
              ) : (
                <Eye aria-hidden="true" />
              )}
            </Button>
          </div>
          <FieldMessages
            errorId={getErrorId("password")}
            errorText={passwordErrorText}
            hintId={passwordHintId}
            hintText={translatePasswordReset("passwordHint")}
          />
        </Field>

        <Field>
          <Label htmlFor={fieldIds.passwordRepeat}>
            {translatePasswordReset("passwordRepeatLabel")}
          </Label>
          {/* The repeat has its own show/hide button. */}
          <div className="relative">
            <Input
              id={fieldIds.passwordRepeat}
              type={isPasswordRepeatVisible ? "text" : "password"}
              autoComplete="new-password"
              className="pr-12"
              aria-invalid={
                passwordRepeatErrorText !== undefined ? true : undefined
              }
              aria-describedby={
                passwordRepeatErrorText !== undefined
                  ? getErrorId("passwordRepeat")
                  : undefined
              }
              {...register("passwordRepeat")}
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="absolute inset-y-0 right-2 my-auto size-8 pointer-coarse:right-0 pointer-coarse:size-11"
              aria-controls={fieldIds.passwordRepeat}
              aria-label={
                isPasswordRepeatVisible
                  ? translatePasswordReset("hideRepeatedPassword")
                  : translatePasswordReset("showRepeatedPassword")
              }
              onClick={() =>
                setIsPasswordRepeatVisible((wasVisible) => !wasVisible)
              }
            >
              {isPasswordRepeatVisible ? (
                <EyeOff aria-hidden="true" />
              ) : (
                <Eye aria-hidden="true" />
              )}
            </Button>
          </div>
          <FieldMessages
            errorId={getErrorId("passwordRepeat")}
            errorText={passwordRepeatErrorText}
          />
        </Field>

        {/* While the request runs, the button shows a spinner and blocks a
            second submit (UI_DESIGN §11). The light sweep runs once
            (MEMORY D-315 P5, as D-312 P4); the arrow after the text gives
            way to the spinner, which stays after the text (MEMORY
            D-247). */}
        <div className="pt-1">
          <Button
            type="submit"
            size="lg"
            className="btn-sweep w-full"
            isLoading={setNewPassword.isPending}
            onMouseDown={keepFieldFocusOnMouseDown}
          >
            {translatePasswordReset("newPasswordSubmit")}
            {!setNewPassword.isPending && (
              <ArrowRight aria-hidden="true" data-icon="inline-end" />
            )}
          </Button>
        </div>
      </form>
    </div>
  );
}
