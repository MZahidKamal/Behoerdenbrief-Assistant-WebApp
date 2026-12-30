"use client";

/**
 * The 2FA code step of the login (SCREENS S-03) and of the password reset
 * (SCREENS S-06; PRD A-03; SECURITY §4.1): after the password or the reset
 * link, a user with 2FA enters the 6-digit code from the authenticator app.
 * It uses only Design System v1.1 parts; its own look comes later (MEMORY
 * D-292).
 */
import { zodResolver } from "@hookform/resolvers/zod";
import type { UseMutationResult } from "@tanstack/react-query";
import { useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useVerifySecondFactor } from "@/features/users/hooks/useVerifySecondFactor";
import {
  getLoginErrorKind,
  SecondFactorCodeError,
} from "@/features/users/login-errors";
import type { OwnAccount } from "@/features/users/login-redirect";
import {
  secondFactorCodeFormSchema,
  type SecondFactorCodeFormInput,
  type SecondFactorCodeFormValues,
} from "@/features/users/second-factor-code-schema";
import { useApiErrorText } from "@/lib/api";
import { endBrowserSession } from "@/lib/browser-logout";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";
import { useClearSecretsOnLeave } from "@/lib/useClearSecretsOnLeave";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

// The ids of the code field, its hint and its error text.
const codeFieldId = "login-second-factor-code";
const codeHintId = `${codeFieldId}-hint`;
const codeErrorId = `${codeFieldId}-error`;

// The field error of a wrong or expired code.
const codeWrongErrorCode = "second_factor_code_wrong";

/** Props of the SecondFactorStep component. */
export type SecondFactorStepProps = {
  /** Called with the own account after a good code. */
  onLoggedIn: (ownAccount: OwnAccount) => void;
  /** Called after Cancel ended the waiting login. */
  onCancelled: () => void;
};

/**
 * The code step of the login.
 *
 * @param props - The component props.
 * @param props.onLoggedIn - Called with the own account after a good code.
 * @param props.onCancelled - Called after Cancel ended the waiting login.
 * @returns The step with its messages.
 */
export function SecondFactorStep({
  onLoggedIn,
  onCancelled,
}: SecondFactorStepProps) {
  const verifySecondFactor = useVerifySecondFactor();
  return (
    <SecondFactorCodeStep
      verifySecondFactor={verifySecondFactor}
      onVerified={onLoggedIn}
      onCancelled={onCancelled}
    />
  );
}

/** Props of the SecondFactorCodeStep component. */
export type SecondFactorCodeStepProps<Result> = {
  /** The mutation that checks the code; its variable is the code. */
  verifySecondFactor: UseMutationResult<Result, Error, string>;
  /** Called with the result of the mutation after a good code, if given. */
  onVerified?: (result: Result) => void;
  /** Called after Cancel ended the session in this browser. */
  onCancelled: () => void;
};

/**
 * The code step that the login and the password reset share: one code
 * field, the Verify button and Cancel. A wrong code shows at its field and
 * in the error summary; any other error shows in an alert.
 *
 * @param props - The component props.
 * @param props.verifySecondFactor - The mutation that checks the code.
 * @param props.onVerified - Called with its result after a good code.
 * @param props.onCancelled - Called after Cancel ended the session.
 * @returns The step with its messages.
 */
export function SecondFactorCodeStep<Result>({
  verifySecondFactor,
  onVerified,
  onCancelled,
}: SecondFactorCodeStepProps<Result>) {
  const translateLogin = useTranslations("login");
  const translateFieldError = useTranslations("fieldErrors");
  const translateError = useTranslations("errors");
  const translateLogout = useTranslations("logout");
  const getApiErrorText = useApiErrorText();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);
  const [isCancelling, setIsCancelling] = useState(false);
  const [hasCancelFailed, setHasCancelFailed] = useState(false);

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
  useClearSecretsOnLeave(() => setValue("code", ""), verifySecondFactor);

  // When the step opens, the focus goes to the code field, once.
  useEffect(() => {
    document.getElementById(codeFieldId)?.focus();
  }, []);

  // After each failed submit, the focus moves to the error summary once it
  // is on the page (the same rule as the login form).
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

  // Check the code. A wrong code goes to its field and the summary.
  function sendCode(formValues: SecondFactorCodeFormValues) {
    setHasCancelFailed(false);
    verifySecondFactor.mutate(formValues.code, {
      onSuccess: (result) => {
        onVerified?.(result);
      },
      onError: (error) => {
        if (
          error instanceof SecondFactorCodeError &&
          getLoginErrorKind(error.status) === "invalid_login"
        ) {
          setError("code", { type: "server", message: codeWrongErrorCode });
          showErrorSummary();
        }
      },
    });
  }

  // End the waiting session in this browser only; the page then decides what
  // shows next.
  // After an error the session is still there, so the button works again.
  async function cancelSecondFactor() {
    setHasCancelFailed(false);
    setIsCancelling(true);
    try {
      await endBrowserSession();
    } catch {
      setHasCancelFailed(true);
      setIsCancelling(false);
      return;
    }
    onCancelled();
  }

  /** Give the text of the alert, or undefined for no alert. */
  function getStepErrorText(error: Error | null): string | undefined {
    if (error === null) {
      return undefined;
    }
    if (error instanceof SecondFactorCodeError) {
      const loginErrorKind = getLoginErrorKind(error.status);
      // A wrong code is shown at its field instead.
      return loginErrorKind === "invalid_login"
        ? undefined
        : translateError(loginErrorKind);
    }
    return getApiErrorText(error);
  }

  const stepErrorText = getStepErrorText(verifySecondFactor.error);

  return (
    // 16px between the blocks, as on the login form (S-03 spec.md §3.2).
    <div className="flex flex-col gap-4">
      <h1 className="text-h1 text-foreground">
        {translateLogin("secondFactorTitle")}
      </h1>
      <p className="text-body text-foreground">
        {translateLogin("secondFactorText")}
      </p>

      {/* Error summary after a failed submit, with a link to the field
          (UI_DESIGN §11). It can take the focus, but not by Tab. */}
      {failedSubmitCount > 0 && codeErrorText !== undefined && (
        <ErrorSummary
          ref={errorSummaryRef}
          title={translateLogin("errorSummaryTitle")}
          items={[
            {
              targetId: codeFieldId,
              text: translateLogin("errorSummaryItem", {
                fieldLabel: translateLogin("secondFactorCodeLabel"),
                errorText: codeErrorText,
              }),
            },
          ]}
        />
      )}

      {stepErrorText !== undefined && (
        <Alert variant="error">
          <AlertTitle>{translateLogin("apiErrorTitle")}</AlertTitle>
          <AlertDescription>{stepErrorText}</AlertDescription>
        </Alert>
      )}

      {/* Cancel could not remove the session from the browser. */}
      {hasCancelFailed && (
        <Alert variant="error">
          <AlertTitle>{translateLogout("errorText")}</AlertTitle>
        </Alert>
      )}

      <form
        noValidate
        onSubmit={handleSubmit(sendCode, showErrorSummary)}
        className="flex flex-col gap-4"
      >
        <Field>
          <Label htmlFor={codeFieldId}>
            {translateLogin("secondFactorCodeLabel")}
          </Label>
          <Input
            id={codeFieldId}
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            aria-invalid={codeErrorText !== undefined ? true : undefined}
            // The error first, then the hint: the order they show in.
            aria-describedby={joinDescriptionIds([
              codeErrorText !== undefined && codeErrorId,
              codeHintId,
            ])}
            {...register("code")}
          />
          <FieldMessages
            errorId={codeErrorId}
            errorText={codeErrorText}
            hintId={codeHintId}
            hintText={translateLogin("secondFactorCodeHint")}
          />
        </Field>

        {/* While the check runs, Verify shows a spinner and Cancel blocks,
            and the other way round (UI_DESIGN §11). */}
        <Button
          type="submit"
          size="lg"
          className="w-full"
          disabled={isCancelling}
          isLoading={verifySecondFactor.isPending}
          onMouseDown={keepFieldFocusOnMouseDown}
        >
          {translateLogin("secondFactorSubmit")}
        </Button>
        {/* The field keeps the focus on mouse down, so its blur check
            cannot move this button away before the click ends. */}
        <Button
          type="button"
          variant="outline"
          className="w-full"
          disabled={verifySecondFactor.isPending}
          isLoading={isCancelling}
          onMouseDown={keepFieldFocusOnMouseDown}
          onClick={() => void cancelSecondFactor()}
        >
          {translateLogin("secondFactorCancel")}
        </Button>
      </form>
    </div>
  );
}
