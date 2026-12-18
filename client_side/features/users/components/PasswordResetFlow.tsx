"use client";

/**
 * The password reset page content (SCREENS S-06, MEMORY D-236): without a
 * reset link the request form; with a link first the link check, then the
 * new-password form. A link that does not work, or is too old, leads back
 * to the request form with a message.
 */
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { LoadingText } from "@/components/ui/LoadingText";
import {
  NewPasswordForm,
  type NewLinkReason,
} from "@/features/users/components/NewPasswordForm";
import { PasswordResetRequestForm } from "@/features/users/components/PasswordResetRequestForm";
import { useCheckRecoveryLink } from "@/features/users/hooks/useCheckRecoveryLink";
import {
  getRecoveryLinkErrorKind,
  readRecoveryTokenHash,
  RecoveryLinkFailedError,
  type RecoveryLinkErrorKind,
} from "@/features/users/password-reset-errors";

/** The path of the page; the reset link opens it with a query. */
export const resetPasswordPath = "/reset-password";

/** Why the page shows the request form with a message. */
type LinkProblem = RecoveryLinkErrorKind | NewLinkReason;

// Nothing changes the answer of readIsBrowser while the page is open.
function subscribeToNothing(): () => void {
  return () => undefined;
}

// In the browser the page can read its URL.
function readIsBrowser(): boolean {
  return true;
}

// On the server there is no URL to read; the first browser render matches
// it, so there is no hydration mismatch.
function readIsBrowserOnServer(): boolean {
  return false;
}

/**
 * The page content. On the server and on the first browser render it
 * shows only the title; then the browser reads the URL once.
 *
 * @returns The title and the step of the password reset.
 */
export function PasswordResetFlow() {
  const translatePasswordReset = useTranslations("passwordReset");
  const isBrowser = useSyncExternalStore(
    subscribeToNothing,
    readIsBrowser,
    readIsBrowserOnServer,
  );

  if (!isBrowser) {
    return (
      <h1 className="text-h1 text-foreground">
        {translatePasswordReset("title")}
      </h1>
    );
  }
  return <PasswordResetSteps />;
}

/** The message above the request form when a link does not work. */
function LinkProblemAlert({ linkProblem }: { linkProblem: LinkProblem }) {
  const translatePasswordReset = useTranslations("passwordReset");
  const translateError = useTranslations("errors");

  if (linkProblem === "invalid_link") {
    return (
      <Alert variant="error">
        <AlertTitle>{translatePasswordReset("invalidLinkTitle")}</AlertTitle>
        <AlertDescription>
          {translatePasswordReset("invalidLinkText")}
        </AlertDescription>
      </Alert>
    );
  }
  if (linkProblem === "link_too_old") {
    return (
      <Alert variant="error">
        <AlertTitle>{translatePasswordReset("linkTooOldTitle")}</AlertTitle>
        <AlertDescription>
          {translatePasswordReset("linkTooOldText")}
        </AlertDescription>
      </Alert>
    );
  }
  return (
    <Alert variant="error">
      <AlertTitle>{translatePasswordReset("apiErrorTitle")}</AlertTitle>
      <AlertDescription>{translateError(linkProblem)}</AlertDescription>
    </Alert>
  );
}

// The steps; rendered only in the browser, so the URL can be read in the
// first render.
function PasswordResetSteps() {
  const translatePasswordReset = useTranslations("passwordReset");
  const checkRecoveryLink = useCheckRecoveryLink();
  const { mutate: startLinkCheck } = checkRecoveryLink;
  // The token hash is read once; the URL loses it before the check.
  const [recoveryTokenHash] = useState(() =>
    readRecoveryTokenHash(window.location.search),
  );
  // A link can be checked only once, also when React runs effects twice.
  const hasStartedLinkCheckRef = useRef(false);
  const [newLinkReason, setNewLinkReason] = useState<NewLinkReason | null>(
    null,
  );

  // Remove the token hash from the URL and the history first, then check
  // it with Supabase Auth.
  useEffect(() => {
    if (recoveryTokenHash === null || hasStartedLinkCheckRef.current) {
      return;
    }
    hasStartedLinkCheckRef.current = true;
    window.history.replaceState(null, "", resetPasswordPath);
    startLinkCheck(recoveryTokenHash);
  }, [recoveryTokenHash, startLinkCheck]);

  // While the link is checked: only the title and a status text.
  const isCheckingLink =
    recoveryTokenHash !== null &&
    newLinkReason === null &&
    !checkRecoveryLink.isError &&
    !checkRecoveryLink.isSuccess;
  if (isCheckingLink) {
    return (
      <div className="flex flex-col gap-6">
        <h1 className="text-h1 text-foreground">
          {translatePasswordReset("title")}
        </h1>
        <LoadingText text={translatePasswordReset("checkingLinkText")} />
      </div>
    );
  }

  // The link works: the new-password form.
  if (checkRecoveryLink.isSuccess && newLinkReason === null) {
    return (
      <div className="flex flex-col gap-6">
        <h1 className="text-h1 text-foreground">
          {translatePasswordReset("newPasswordTitle")}
        </h1>
        <NewPasswordForm onNewLinkNeeded={setNewLinkReason} />
      </div>
    );
  }

  // No link, or a link that does not work: the request form.
  let linkProblem: LinkProblem | null = newLinkReason;
  if (linkProblem === null && checkRecoveryLink.error !== null) {
    linkProblem =
      checkRecoveryLink.error instanceof RecoveryLinkFailedError
        ? getRecoveryLinkErrorKind(checkRecoveryLink.error.status)
        : "service_unavailable";
  }
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-h1 text-foreground">
        {translatePasswordReset("title")}
      </h1>
      {linkProblem !== null && <LinkProblemAlert linkProblem={linkProblem} />}
      <PasswordResetRequestForm />
    </div>
  );
}
