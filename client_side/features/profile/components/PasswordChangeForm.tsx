"use client";

/**
 * The password change form on the profile page (SCREENS S-13; PRD A-02;
 * SECURITY §4.1): the current password, then the new password twice.
 * Save logs in again with the current password (Supabase Auth) and sends
 * the new password to the backend (`POST /me/password`, MEMORY D-170).
 * The form tells its parent how it closed; the parent removes it then, so
 * no typed password stays on the page (MEMORY D-237).
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { Eye, EyeOff } from "lucide-react";
import { useTranslations, type Messages } from "next-intl";
import { useEffect, useMemo, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useChangeOwnPassword } from "@/features/profile/hooks/useChangeOwnPassword";
import {
  createPasswordChangeFormSchema,
  type PasswordChangeFieldName,
  type PasswordChangeFormInput,
  type PasswordChangeFormValues,
} from "@/features/profile/password-change-form-schema";
import {
  getLoginErrorKind,
  LoginFailedError,
  SecondFactorCodeError,
} from "@/features/users/login-errors";
import { ApiError, useApiErrorText } from "@/lib/api";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";
import { useClearSecretsOnLeave } from "@/lib/useClearSecretsOnLeave";

/** How the form closed: saved or cancelled. */
export type PasswordChangeFormCloseResult = "saved" | "cancelled";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

/** One key of the `profile` group in the message files. */
type ProfileMessageKey = keyof Messages["profile"];

/** A field error that the server or Supabase Auth caused. */
type ServerFieldError = {
  fieldName: PasswordChangeFieldName;
  code: FieldErrorMessageKey;
};

// The API code of a leaked or refused new password; shown at its field.
const passwordRejectedErrorCode = "password_rejected";

// The API code when the new login is older than 5 minutes (API_DESIGN
// §2.4); the user enters the current password again.
const recentLoginRequiredErrorCode = "recent_login_required";

// A password field: every field except the 2FA code.
type PasswordFieldName = Exclude<PasswordChangeFieldName, "secondFactorCode">;

// Password fields in the order of the form; the error summary keeps this
// order, and the 2FA code comes last (MEMORY D-292).
const passwordFieldNames: PasswordFieldName[] = [
  "currentPassword",
  "password",
  "passwordRepeat",
];

// The id of each field's input; labels, hints and errors refer to it.
const fieldIds: Record<PasswordChangeFieldName, string> = {
  currentPassword: "password-change-current-password",
  password: "password-change-new-password",
  passwordRepeat: "password-change-new-password-repeat",
  secondFactorCode: "password-change-second-factor-code",
};

// Password managers fill the current password and offer a new one.
const fieldAutoCompleteValues: Record<PasswordFieldName, string> = {
  currentPassword: "current-password",
  password: "new-password",
  passwordRepeat: "new-password",
};

// The label of each field, also for the error summary.
const fieldLabelKeys = {
  currentPassword: "currentPasswordLabel",
  password: "newPasswordLabel",
  passwordRepeat: "passwordRepeatLabel",
  secondFactorCode: "twoFactorCodeLabel",
} as const satisfies Record<PasswordChangeFieldName, ProfileMessageKey>;

// The texts of each field: its label and the names of the show and hide
// button.
const fieldTextKeys = {
  currentPassword: {
    label: "currentPasswordLabel",
    show: "showCurrentPassword",
    hide: "hideCurrentPassword",
  },
  password: {
    label: "newPasswordLabel",
    show: "showNewPassword",
    hide: "hideNewPassword",
  },
  passwordRepeat: {
    label: "passwordRepeatLabel",
    show: "showRepeatedPassword",
    hide: "hideRepeatedPassword",
  },
} as const satisfies Record<
  PasswordFieldName,
  Record<"label" | "show" | "hide", ProfileMessageKey>
>;

// An empty form.
const emptyFormValues: PasswordChangeFormInput = {
  currentPassword: "",
  password: "",
  passwordRepeat: "",
};

/** Give the id of a field's hint. */
function getHintId(fieldName: PasswordChangeFieldName): string {
  return `${fieldIds[fieldName]}-hint`;
}

/** Give the id of a field's error text. */
function getErrorId(fieldName: PasswordChangeFieldName): string {
  return `${fieldIds[fieldName]}-error`;
}

/**
 * Give the field error of a failed change, or undefined. A refused
 * current password goes to its field: the user is logged in already, so
 * the text tells nothing about other accounts. A refused new password
 * goes to the new password field.
 */
function getServerFieldError(error: Error): ServerFieldError | undefined {
  if (
    error instanceof LoginFailedError &&
    getLoginErrorKind(error.status) === "invalid_login"
  ) {
    return { fieldName: "currentPassword", code: "current_password_wrong" };
  }
  if (
    error instanceof SecondFactorCodeError &&
    getLoginErrorKind(error.status) === "invalid_login"
  ) {
    return { fieldName: "secondFactorCode", code: "second_factor_code_wrong" };
  }
  if (error instanceof ApiError && error.code === passwordRejectedErrorCode) {
    return { fieldName: "password", code: passwordRejectedErrorCode };
  }
  return undefined;
}

/** The props of the password change form. */
type PasswordChangeFormProps = {
  /** The email of the own account, for the new login. */
  email: string;
  /**
   * True for a user with 2FA: the form then asks for the code from the
   * authenticator app, because the new login must pass it (MEMORY D-292).
   */
  isSecondFactorCodeRequired?: boolean;
  /**
   * Set only while the 2FA state is not known: Save then loads it first,
   * and sends nothing when it cannot load or when a code is needed.
   */
  loadIsSecondFactorCodeRequired?: () => Promise<boolean>;
  /** Called once when the form is done: saved or cancelled. */
  onClosed: (closeResult: PasswordChangeFormCloseResult) => void;
};

/**
 * The password change form with its three fields (four with 2FA), the
 * field checks, the new login, the save with `POST /me/password` and the
 * Cancel button.
 *
 * @returns The form with its error summary and error alert.
 */
export function PasswordChangeForm({
  email,
  isSecondFactorCodeRequired = false,
  loadIsSecondFactorCodeRequired,
  onClosed,
}: PasswordChangeFormProps) {
  const translateProfile = useTranslations("profile");
  const translateCompleteProfile = useTranslations("completeProfile");
  const translateFieldError = useTranslations("fieldErrors");
  const translateError = useTranslations("errors");
  const getApiErrorText = useApiErrorText();
  const changeOwnPassword = useChangeOwnPassword();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);
  const [visibleFieldNames, setVisibleFieldNames] = useState<
    ReadonlySet<PasswordFieldName>
  >(new Set());
  // The check of an unknown 2FA state at Save.
  const [isCheckingSecondFactor, setIsCheckingSecondFactor] = useState(false);
  const [hasSecondFactorCheckFailed, setHasSecondFactorCheckFailed] =
    useState(false);
  // The user can turn 2FA on or off below the open form, so the schema
  // follows the current state, like the code field.
  const passwordChangeFormSchema = useMemo(
    () => createPasswordChangeFormSchema(isSecondFactorCodeRequired),
    [isSecondFactorCodeRequired],
  );
  // The fields in the order of the form, for the error summary.
  const formFieldNames: PasswordChangeFieldName[] = isSecondFactorCodeRequired
    ? [...passwordFieldNames, "secondFactorCode"]
    : passwordFieldNames;

  // Fields are checked when they lose focus and on submit (UI_DESIGN §11).
  // After a failed submit the focus goes to the error summary.
  const {
    register,
    handleSubmit,
    setError,
    reset,
    formState: { errors },
  } = useForm<PasswordChangeFormInput, unknown, PasswordChangeFormValues>({
    resolver: zodResolver(passwordChangeFormSchema),
    defaultValues: emptyFormValues,
    mode: "onBlur",
    shouldFocusError: false,
  });
  // Every field of this form is a secret. After a success the parent removes
  // the form; this is for a user who leaves the page while Save still runs or
  // after an error.
  useClearSecretsOnLeave(reset, changeOwnPassword);

  // When the form opens, the focus goes to the current password, once.
  useEffect(() => {
    document.getElementById(fieldIds.currentPassword)?.focus();
  }, []);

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
    fieldName: PasswordChangeFieldName,
  ): string | undefined {
    const fieldErrorCode = errors[fieldName]?.message;
    if (fieldErrorCode === undefined) {
      return undefined;
    }
    // The codes come from passwordChangeFormSchema and from
    // getServerFieldError; each one has a text.
    return translateFieldError(fieldErrorCode as FieldErrorMessageKey);
  }

  // Count failed submits, so the effect above moves the focus each time.
  function showErrorSummary() {
    setFailedSubmitCount((previousCount) => previousCount + 1);
  }

  // Show or hide the typed password of one field.
  function toggleFieldVisibility(fieldName: PasswordFieldName) {
    setVisibleFieldNames((previousFieldNames) => {
      const nextFieldNames = new Set(previousFieldNames);
      if (!nextFieldNames.delete(fieldName)) {
        nextFieldNames.add(fieldName);
      }
      return nextFieldNames;
    });
  }

  // Log in again and send the new password. A refused password goes to
  // its field and the error summary; any other error is shown above the
  // form, and the typed values stay.
  function sendPasswordChange(formValues: PasswordChangeFormValues) {
    changeOwnPassword.mutate(
      {
        email,
        currentPassword: formValues.currentPassword,
        newPassword: formValues.password,
        secondFactorCode: isSecondFactorCodeRequired
          ? formValues.secondFactorCode
          : undefined,
      },
      {
        onSuccess: () => {
          onClosed("saved");
        },
        onError: (error) => {
          const serverFieldError = getServerFieldError(error);
          if (serverFieldError === undefined) {
            return;
          }
          setError(serverFieldError.fieldName, {
            type: "server",
            message: serverFieldError.code,
          });
          showErrorSummary();
        },
      },
    );
  }

  // Save: while the 2FA state is not known, load it before anything is
  // sent, so no change goes out without a needed code.
  async function checkSecondFactorAndSend(formValues: PasswordChangeFormValues) {
    setHasSecondFactorCheckFailed(false);
    if (loadIsSecondFactorCodeRequired !== undefined) {
      setIsCheckingSecondFactor(true);
      try {
        if (await loadIsSecondFactorCodeRequired()) {
          setError("secondFactorCode", { message: "six_digits_required" });
          showErrorSummary();
          return;
        }
      } catch {
        setHasSecondFactorCheckFailed(true);
        return;
      } finally {
        setIsCheckingSecondFactor(false);
      }
    }
    sendPasswordChange(formValues);
  }

  /**
   * Give the text of the alert above the form, or undefined when there is
   * no alert. A field error has no alert. A 401 or a deleted account ends
   * the session in ExpiredSessionHandler, which loads the login page, so
   * these errors get no alert either.
   */
  function getChangeErrorText(error: Error | null): string | undefined {
    if (
      error === null ||
      isEndedSessionError(error) ||
      isAccountDeletedError(error)
    ) {
      return undefined;
    }
    if (
      error instanceof LoginFailedError ||
      error instanceof SecondFactorCodeError
    ) {
      const loginErrorKind = getLoginErrorKind(error.status);
      // A wrong current password or 2FA code is shown at its field instead.
      return loginErrorKind === "invalid_login"
        ? undefined
        : translateError(loginErrorKind);
    }
    if (!(error instanceof ApiError)) {
      return getApiErrorText(error);
    }
    // A refused new password is shown at its field instead.
    if (error.code === passwordRejectedErrorCode) {
      return undefined;
    }
    if (error.code === recentLoginRequiredErrorCode) {
      return translateProfile("recentLoginRequiredText");
    }
    return getApiErrorText(error);
  }

  /** Render one password field with its label, hint, button and error. */
  function renderPasswordField(
    fieldName: PasswordFieldName,
    hintText?: string,
  ) {
    const errorText = getFieldErrorText(fieldName);
    const isVisible = visibleFieldNames.has(fieldName);
    const textKeys = fieldTextKeys[fieldName];
    return (
      <Field>
        <Label htmlFor={fieldIds[fieldName]}>
          {translateProfile(textKeys.label)}
        </Label>
        {/* The button shows or hides the password (UI_DESIGN §11). */}
        <div className="relative">
          <Input
            id={fieldIds[fieldName]}
            type={isVisible ? "text" : "password"}
            autoComplete={fieldAutoCompleteValues[fieldName]}
            className="pr-11"
            aria-invalid={errorText !== undefined ? true : undefined}
            // The error first, then the hint: the order they show in.
            aria-describedby={joinDescriptionIds([
              errorText !== undefined && getErrorId(fieldName),
              hintText !== undefined && getHintId(fieldName),
            ])}
            {...register(fieldName)}
          />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="absolute inset-y-0 right-2 my-auto size-8 pointer-coarse:right-0 pointer-coarse:size-11"
            aria-controls={fieldIds[fieldName]}
            aria-label={translateProfile(
              isVisible ? textKeys.hide : textKeys.show,
            )}
            onClick={() => {
              toggleFieldVisibility(fieldName);
            }}
          >
            {isVisible ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
          </Button>
        </div>
        <FieldMessages
          errorId={getErrorId(fieldName)}
          errorText={errorText}
          hintId={getHintId(fieldName)}
          hintText={hintText}
        />
      </Field>
    );
  }

  /** Render the 2FA code field with its label, hint and error. */
  function renderSecondFactorCodeField() {
    const errorText = getFieldErrorText("secondFactorCode");
    return (
      <Field>
        <Label htmlFor={fieldIds.secondFactorCode}>
          {translateProfile(fieldLabelKeys.secondFactorCode)}
        </Label>
        <Input
          id={fieldIds.secondFactorCode}
          type="text"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          className="max-w-[200px] font-mono text-[18px] font-normal tracking-[0.4em] md:text-[18px]"
          aria-invalid={errorText !== undefined ? true : undefined}
          // The error first, then the hint: the order they show in.
          aria-describedby={joinDescriptionIds([
            errorText !== undefined && getErrorId("secondFactorCode"),
            getHintId("secondFactorCode"),
          ])}
          {...register("secondFactorCode")}
        />
        <FieldMessages
          errorId={getErrorId("secondFactorCode")}
          errorText={errorText}
          hintId={getHintId("secondFactorCode")}
          hintText={translateProfile("twoFactorCodeHint")}
        />
      </Field>
    );
  }

  // The errors for the summary, in the order of the form.
  const errorSummaryItems = formFieldNames.flatMap((fieldName) => {
    const errorText = getFieldErrorText(fieldName);
    return errorText === undefined ? [] : [{ fieldName, errorText }];
  });
  const changeErrorText = hasSecondFactorCheckFailed
    ? translateError("service_unavailable")
    : getChangeErrorText(changeOwnPassword.error);
  const isBusy = isCheckingSecondFactor || changeOwnPassword.isPending;
  const hasErrorSummary = failedSubmitCount > 0 && errorSummaryItems.length > 0;

  return (
    <div className="grid gap-8">
      {(hasErrorSummary || changeErrorText !== undefined) && (
        <div className="grid gap-4">
          {/* Error summary after a failed submit, with a link to each field
              (UI_DESIGN §11). It can take the focus, but not by Tab. */}
          {hasErrorSummary && (
            <ErrorSummary
              ref={errorSummaryRef}
              title={translateCompleteProfile("errorSummaryTitle")}
              items={errorSummaryItems.map(({ fieldName, errorText }) => ({
                targetId: fieldIds[fieldName],
                text: translateCompleteProfile("errorSummaryItem", {
                  fieldLabel: translateProfile(fieldLabelKeys[fieldName]),
                  errorText,
                }),
              }))}
            />
          )}

          {/* Every other error shows the text for its code (RULES §5). */}
          {changeErrorText !== undefined && (
            <Alert variant="error">
              <AlertTitle>{translateProfile("passwordErrorTitle")}</AlertTitle>
              <AlertDescription>{changeErrorText}</AlertDescription>
            </Alert>
          )}
        </div>
      )}

      {/* One column, at most 520px wide (S-13 v2.3 design.html `pw-form`). */}
      <form
        noValidate
        onSubmit={handleSubmit(checkSecondFactorAndSend, showErrorSummary)}
        className="grid max-w-[520px] gap-4"
      >
        {renderPasswordField("currentPassword")}
        {renderPasswordField("password", translateProfile("passwordHint"))}
        {renderPasswordField("passwordRepeat")}
        {isSecondFactorCodeRequired && renderSecondFactorCodeField()}

        {/* While the request runs, Save shows a spinner and both buttons
            block (UI_DESIGN §11). */}
        <div className="flex flex-col gap-2.5 pt-1 md:flex-row md:items-center">
          <Button
            type="submit"
            className="btn-sweep"
            isLoading={isBusy}
            onMouseDown={keepFieldFocusOnMouseDown}
          >
            {translateProfile("savePasswordButton")}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={isBusy}
            onMouseDown={keepFieldFocusOnMouseDown}
            onClick={() => {
              onClosed("cancelled");
            }}
          >
            {translateProfile("cancelButton")}
          </Button>
        </div>
      </form>
    </div>
  );
}
