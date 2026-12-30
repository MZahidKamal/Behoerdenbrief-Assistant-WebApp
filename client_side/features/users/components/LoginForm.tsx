"use client";

/**
 * The login form (SCREENS S-03; PRD A-01): email and password, the login
 * with Supabase Auth in the browser, one general message for a refused
 * login (SECURITY §4.1), and the links to the other auth pages.
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { cn } from "@/lib/class-name-merge";
import { ArrowRight, Eye, EyeOff } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, linkClassName } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SecondFactorStep } from "@/features/users/components/SecondFactorStep";
import { useLogIn } from "@/features/users/hooks/useLogIn";
import {
  getLoginErrorKind,
  LoginFailedError,
} from "@/features/users/login-errors";
import {
  loginFormSchema,
  type LoginFieldName,
  type LoginFormInput,
  type LoginFormValues,
} from "@/features/users/login-form-schema";
import {
  getPathAfterLogin,
  getSafeNextPath,
  type OwnAccount,
} from "@/features/users/login-redirect";
import { splitTitleAtLastWord } from "@/lib/accent-text-split";
import { ApiError, useApiErrorText } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { keepFieldFocusOnMouseDown } from "@/lib/form-fields";
import { isOvertakenLogoutRunning } from "@/lib/browser-logout";
import { replaceLocation } from "@/lib/browser-navigation";
import {
  accountDeletedReason,
  changeUnconfirmedReason,
  loginPath,
  passwordChangedReason,
  sessionEndedReason,
} from "@/lib/session-end";
import { useClearSecretsOnLeave } from "@/lib/useClearSecretsOnLeave";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

// The API code of a deleted account (SCREENS §1.1).
const accountDeletedErrorCode = "account_deleted";

// Fields in the order of the form; the error summary keeps this order.
const loginFieldNames: LoginFieldName[] = ["email", "password"];

// The id of each field's input; labels and errors refer to it.
const fieldIds: Record<LoginFieldName, string> = {
  email: "login-email",
  password: "login-password",
};

// The key of each field's label text in the `login` messages.
const fieldLabelKeys = {
  email: "emailLabel",
  password: "passwordLabel",
} as const satisfies Record<LoginFieldName, keyof Messages["login"]>;

// An empty form.
const emptyFormValues: LoginFormInput = { email: "", password: "" };

/** Give the id of a field's error text. */
function getErrorId(fieldName: LoginFieldName): string {
  return `${fieldIds[fieldName]}-error`;
}

// The query of the login page does not change while the form is open,
// so the `reason` store has nothing to subscribe to.
function subscribeToNothing(): () => void {
  return () => undefined;
}

// In the browser: why ExpiredSessionHandler sent the user here, for
// example after the session ended (MEMORY D-234) or after a new password
// (MEMORY D-236); null without a reason.
function readLoginReason(): string | null {
  return new URLSearchParams(window.location.search).get("reason");
}

// On the server there is no query to read; the first browser render
// matches it, so there is no hydration mismatch.
function readLoginReasonOnServer(): string | null {
  return null;
}

/**
 * The login form. After the login it goes to the page that `GET /me`
 * and the `next` query value pick (SCREENS §1.1).
 *
 * @returns The form with its messages and links.
 */
export function LoginForm() {
  const translateLogin = useTranslations("login");
  const translateFieldError = useTranslations("fieldErrors");
  const translateError = useTranslations("errors");
  const getApiErrorText = useApiErrorText();
  const router = useRouter();
  const logIn = useLogIn();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const accountDeletedAlertRef = useRef<HTMLDivElement>(null);
  const sessionEndedAlertRef = useRef<HTMLDivElement>(null);
  const passwordChangedAlertRef = useRef<HTMLDivElement>(null);
  const loginReason = useSyncExternalStore(
    subscribeToNothing,
    readLoginReason,
    readLoginReasonOnServer,
  );
  const isSessionEnded = loginReason === sessionEndedReason;
  const isPasswordChanged = loginReason === passwordChangedReason;
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);
  const [isPasswordVisible, setIsPasswordVisible] = useState(false);
  const { status } = useAuthSession();
  // Set during render when a login waits for its 2FA code, also after a
  // reload (React's pattern for storing information from earlier renders).
  // It stays until Cancel, so after a good code the password form does not
  // show again before the redirect (MEMORY D-292).
  const [isSecondFactorStepShown, setIsSecondFactorStepShown] = useState(
    status === "second_factor_required",
  );
  if (status === "second_factor_required" && !isSecondFactorStepShown) {
    setIsSecondFactorStepShown(true);
  }
  // The last change of the user may not be saved (SCREENS §2.3). A user who
  // comes here for the 2FA code only must read it too; after a login on this
  // page the user has read it already.
  const isChangeUnconfirmed = loginReason === changeUnconfirmedReason;
  const isSessionEndAlertShown = isSessionEnded || isChangeUnconfirmed;
  const isAlertAboveCodeStep =
    isChangeUnconfirmed && isSecondFactorStepShown && logIn.isIdle;

  // Fields are checked when they lose focus and on submit (UI_DESIGN §11).
  const {
    register,
    handleSubmit,
    setValue,
    formState: { errors },
  } = useForm<LoginFormInput, unknown, LoginFormValues>({
    resolver: zodResolver(loginFormSchema),
    defaultValues: emptyFormValues,
    mode: "onBlur",
    shouldFocusError: false,
  });
  useClearSecretsOnLeave(() => setValue("password", ""), logIn);

  // The code step takes the place of the password field, but the form state
  // stays; after Cancel the password is typed again.
  useEffect(() => {
    if (isSecondFactorStepShown) {
      setValue("password", "");
    }
  }, [isSecondFactorStepShown, setValue]);

  const isAccountDeleted =
    logIn.error instanceof ApiError &&
    logIn.error.code === accountDeletedErrorCode;
  // A user page got `403 account_deleted`; ExpiredSessionHandler ended the
  // session and sent the browser here (SCREENS §1.1).
  const isAccountDeletedReason = loginReason === accountDeletedReason;
  const isAccountDeletedInfoShown = isAccountDeleted || isAccountDeletedReason;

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

  // The account-deleted message takes the focus, so a screen reader
  // reads it (an info alert has no alert role).
  useEffect(() => {
    if (isAccountDeletedInfoShown) {
      accountDeletedAlertRef.current?.focus();
    }
  }, [isAccountDeletedInfoShown]);

  // The session-ended message takes the focus once, so a screen reader
  // reads why the login is asked for again. It takes the focus again when it
  // moves above the code step, whose field would else have it.
  useEffect(() => {
    if (isSessionEndAlertShown) {
      sessionEndedAlertRef.current?.focus();
    }
  }, [isSessionEndAlertShown, isAlertAboveCodeStep]);

  // The password-changed message takes the focus once, so a screen reader
  // reads it (a success alert has no alert role).
  useEffect(() => {
    if (isPasswordChanged) {
      passwordChangedAlertRef.current?.focus();
    }
  }, [isPasswordChanged]);

  /** Give the text of a field's error, or undefined when it has none. */
  function getFieldErrorText(fieldName: LoginFieldName): string | undefined {
    const fieldErrorCode = errors[fieldName]?.message;
    if (fieldErrorCode === undefined) {
      return undefined;
    }
    // The codes come only from loginFormSchema, and each one has a text.
    return translateFieldError(fieldErrorCode as FieldErrorMessageKey);
  }

  /** Give the text of a failed login. */
  function getLoginErrorText(error: Error): string {
    if (error instanceof LoginFailedError) {
      const loginErrorKind = getLoginErrorKind(error.status);
      return loginErrorKind === "invalid_login"
        ? translateLogin("invalidLoginText")
        : translateError(loginErrorKind);
    }
    return getApiErrorText(error);
  }

  // Count failed submits, so the effect above moves the focus each time.
  function showErrorSummary() {
    setFailedSubmitCount((previousCount) => previousCount + 1);
  }

  /** Give the page that comes after the login. */
  function getNextPath(ownAccount: OwnAccount): string {
    const nextValue = new URLSearchParams(window.location.search).get("next");
    return getPathAfterLogin(
      ownAccount,
      getSafeNextPath(nextValue, window.location.origin),
    );
  }

  // After the login, the next page replaces the login page in the
  // history, so "Back" does not open the form again.
  function goToPageAfterLogin(ownAccount: OwnAccount) {
    router.replace(getNextPath(ownAccount));
  }

  // Log in. A login that waits for its 2FA code gives no account; the new
  // session status then shows the code step.
  function sendLogin(formValues: LoginFormValues) {
    // While Supabase still tries to refresh an old session, it reports a
    // login only after that. The new session is stored already, so a page
    // load goes on with it at once (T-467).
    const isStatusLate = status === "session_unavailable";
    logIn.mutate(formValues, {
      onSuccess: (ownAccount) => {
        if (isStatusLate) {
          const { pathname, search } = window.location;
          replaceLocation(
            ownAccount === null
              ? `${pathname}${search}`
              : getNextPath(ownAccount),
          );
        } else if (ownAccount !== null) {
          goToPageAfterLogin(ownAccount);
        }
      },
    });
  }

  // The errors for the summary, in the order of the form.
  const errorSummaryItems = loginFieldNames.flatMap((fieldName) => {
    const errorText = getFieldErrorText(fieldName);
    return errorText === undefined ? [] : [{ fieldName, errorText }];
  });
  const emailErrorText = getFieldErrorText("email");
  const passwordErrorText = getFieldErrorText("password");

  // The session ended (an API 401 or a refused token refresh), or the 2FA
  // step was missing; the browser came here from ExpiredSessionHandler
  // (SCREENS §2.3). This alert, "password changed" and "account deleted" are
  // statuses that take the focus, but not by Tab (MEMORY D-316 Q1).
  const sessionEndAlert = (
    <Alert
      variant="info"
      role="status"
      ref={sessionEndedAlertRef}
      tabIndex={-1}
    >
      <AlertTitle>{translateLogin("sessionEndedTitle")}</AlertTitle>
      <AlertDescription>
        {translateLogin(
          isChangeUnconfirmed ? "changeUnconfirmedText" : "sessionEndedText",
        )}
      </AlertDescription>
    </Alert>
  );

  // After Cancel, a new login could meet the end of the old logout and lose
  // its session, so the page then loads again.
  function showLoginFormAgain() {
    if (isOvertakenLogoutRunning()) {
      replaceLocation(loginPath);
      return;
    }
    setIsSecondFactorStepShown(false);
  }

  if (isSecondFactorStepShown) {
    return (
      <div className="flex flex-col gap-4">
        {isAlertAboveCodeStep && sessionEndAlert}
        <SecondFactorStep
          onLoggedIn={goToPageAfterLogin}
          onCancelled={showLoginFormAgain}
        />
      </div>
    );
  }

  // The last word of the title is the accent word; the h1 stays one text
  // for screen readers (DESIGN_HANDOFF §5 "Rules to come").
  const titleParts = splitTitleAtLastWord(translateLogin("title"));

  return (
    // 20px between the title, the alerts, the form and the links; 16px
    // between the alerts (S-03 v2.1 design.html).
    <div className="flex flex-col gap-5">
      <h1 className="text-h1 text-foreground">
        {titleParts.leadText}
        {titleParts.accentText !== null && (
          <em className="accent-word">{titleParts.accentText}</em>
        )}
      </h1>

      {/* The alerts and the error summary, when shown; the group takes no
          space without them. */}
      <div className="flex flex-col gap-4 empty:hidden">
        {isSessionEndAlertShown && sessionEndAlert}

        {/* The password was changed with a reset link; the browser came
            here from ExpiredSessionHandler (SCREENS S-06). */}
        {isPasswordChanged && (
          <Alert
            variant="success"
            role="status"
            ref={passwordChangedAlertRef}
            tabIndex={-1}
          >
            <AlertTitle>{translateLogin("passwordChangedTitle")}</AlertTitle>
            <AlertDescription>
              {translateLogin("passwordChangedText")}
            </AlertDescription>
          </Alert>
        )}

        {/* Error summary after a failed submit, with a link to each field
            (UI_DESIGN §11). It can take the focus, but not by Tab. */}
        {failedSubmitCount > 0 && errorSummaryItems.length > 0 && (
          <ErrorSummary
            ref={errorSummaryRef}
            title={translateLogin("errorSummaryTitle")}
            items={errorSummaryItems.map(({ fieldName, errorText }) => ({
              targetId: fieldIds[fieldName],
              text: translateLogin("errorSummaryItem", {
                fieldLabel: translateLogin(fieldLabelKeys[fieldName]),
                errorText,
              }),
            }))}
          />
        )}

        {/* A deleted account: the session is already ended; the message
            leads to reactivation (SCREENS §1.1). */}
        {isAccountDeletedInfoShown && (
          <Alert
            variant="info"
            role="status"
            ref={accountDeletedAlertRef}
            tabIndex={-1}
          >
            <AlertTitle>{translateLogin("accountDeletedTitle")}</AlertTitle>
            <AlertDescription>
              <p>{translateLogin("accountDeletedText")}</p>
              <Link href="/reactivate">
                {translateLogin("reactivateAccountLink")}
              </Link>
            </AlertDescription>
          </Alert>
        )}

        {/* Every other failed login shows one text (SECURITY §4.1). */}
        {logIn.isError && !isAccountDeleted && (
          <Alert variant="error">
            <AlertTitle>{translateLogin("apiErrorTitle")}</AlertTitle>
            <AlertDescription>
              {getLoginErrorText(logIn.error)}
            </AlertDescription>
          </Alert>
        )}
      </div>

      <form
        noValidate
        onSubmit={handleSubmit(sendLogin, showErrorSummary)}
        className="flex flex-col gap-4"
      >
        <Field>
          <Label htmlFor={fieldIds.email}>{translateLogin("emailLabel")}</Label>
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
          <FieldMessages errorId={getErrorId("email")} errorText={emailErrorText} />
        </Field>

        <Field>
          <Label htmlFor={fieldIds.password}>
            {translateLogin("passwordLabel")}
          </Label>
          {/* The button shows or hides the password (UI_DESIGN §11). It is
              32px, 44px on touch screens, and names the input it controls;
              its label says what a press does, so it has no aria-pressed
              (S-03 v2.1 spec.md §2). */}
          <div className="relative">
            <Input
              id={fieldIds.password}
              type={isPasswordVisible ? "text" : "password"}
              autoComplete="current-password"
              className="pr-11"
              aria-invalid={passwordErrorText !== undefined ? true : undefined}
              aria-describedby={
                passwordErrorText !== undefined
                  ? getErrorId("password")
                  : undefined
              }
              {...register("password")}
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="absolute inset-y-0 right-2 my-auto size-8 pointer-coarse:right-0 pointer-coarse:size-11"
              aria-controls={fieldIds.password}
              aria-label={
                isPasswordVisible
                  ? translateLogin("hidePassword")
                  : translateLogin("showPassword")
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
          />
        </Field>

        {/* While the login runs, the button shows a spinner and blocks a
            second submit (UI_DESIGN §11). The arrow after the text (S-03
            spec.md §3.2) gives way to the spinner, which stays after the
            text (MEMORY D-247). */}
        <Button
          type="submit"
          size="lg"
          className="btn-sweep w-full"
          isLoading={logIn.isPending}
          onMouseDown={keepFieldFocusOnMouseDown}
        >
          {translateLogin("submit")}
          {!logIn.isPending && (
            <ArrowRight aria-hidden="true" data-icon="inline-end" />
          )}
        </Button>
      </form>

      {/* The links keep the width of their text, so the focus ring fits
          the text, have the shared link look (MEMORY D-291), and are at
          least 44px high on touch screens. Row 1: forgot password and the
          register prompt; row 2: the email code link (S-03 v2.1 spec.md
          §2). */}
      <div className="flex flex-col gap-2 text-small">
        <div className="flex flex-wrap justify-between gap-x-4 gap-y-2">
          <Link
            href="/reset-password"
            className={cn("tap-target", linkClassName)}
          >
            {translateLogin("forgotPasswordLink")}
          </Link>
          <p className="text-muted-foreground">
            {translateLogin("registerPrompt")}{" "}
            <Link href="/register" className={cn("tap-target", linkClassName)}>
              {translateLogin("registerLink")}
            </Link>
          </p>
        </div>
        {/* Always shown, so an unconfirmed user finds the code page
            without a special error (SCREENS S-03). */}
        <div>
          <Link href="/verify-code" className={cn("tap-target", linkClassName)}>
            {translateLogin("verifyEmailLink")}
          </Link>
        </div>
      </div>
    </div>
  );
}
