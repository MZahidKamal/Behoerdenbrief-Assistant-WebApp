"use client";

/**
 * The password reset page content (SCREENS S-06, MEMORY D-236): without a
 * reset link the request form; with a link first the link check, then for a
 * user with 2FA the code step (MEMORY D-211), then the new-password form. A
 * link that does not work, or is too old, leads back to the request form
 * with a message.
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
import { SecondFactorCodeStep } from "@/features/users/components/SecondFactorStep";
import { useCheckRecoveryLink } from "@/features/users/hooks/useCheckRecoveryLink";
import { useVerifyResetSecondFactor } from "@/features/users/hooks/useVerifyResetSecondFactor";
import {
  getRecoveryLinkErrorKind,
  readRecoveryTokenHash,
  RecoveryLinkFailedError,
  type RecoveryLinkErrorKind,
} from "@/features/users/password-reset-errors";
import { splitTitleAtLastWord } from "@/lib/accent-text-split";
import { replaceLocation } from "@/lib/browser-navigation";
import { loginPath } from "@/lib/session-end";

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

/** The key of a page title in the `passwordReset` messages. */
type PasswordResetTitleKey = "title" | "newPasswordTitle";

/**
 * The page title. The last word of the title key is the accent word
 * (DESIGN_HANDOFF §5 "Rules to come"; S-06 v1.1 spec.md §2); a screen
 * reader still reads one text.
 *
 * @param props - The key of the title text.
 * @returns The page `h1`.
 */
function PasswordResetTitle({ titleKey }: { titleKey: PasswordResetTitleKey }) {
  const translatePasswordReset = useTranslations("passwordReset");
  const titleParts = splitTitleAtLastWord(translatePasswordReset(titleKey));
  return (
    <h1 className="text-h1 text-foreground">
      {titleParts.leadText}
      {titleParts.accentText !== null && (
        <em className="accent-word">{titleParts.accentText}</em>
      )}
    </h1>
  );
}

/**
 * The page content. On the server and on the first browser render it
 * shows only the title; then the browser reads the URL once.
 *
 * @returns The title and the step of the password reset.
 */
export function PasswordResetFlow() {
  const isBrowser = useSyncExternalStore(
    subscribeToNothing,
    readIsBrowser,
    readIsBrowserOnServer,
  );

  if (!isBrowser) {
    return <PasswordResetTitle titleKey="title" />;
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
  const verifyResetSecondFactor = useVerifyResetSecondFactor();
  // Only whether there is a link: the state never keeps the token hash
  // (MEMORY K-137).
  const [hasRecoveryLink] = useState(
    () => readRecoveryTokenHash(window.location.search) !== null,
  );
  // A link can be checked only once, also when React runs effects twice.
  const hasStartedLinkCheckRef = useRef(false);
  const [newLinkReason, setNewLinkReason] = useState<NewLinkReason | null>(
    null,
  );

  // Remove the token hash from the URL and the history first, then check
  // it with Supabase Auth.
  useEffect(() => {
    const recoveryTokenHash = readRecoveryTokenHash(window.location.search);
    if (
      !hasRecoveryLink ||
      recoveryTokenHash === null ||
      hasStartedLinkCheckRef.current
    ) {
      return;
    }
    hasStartedLinkCheckRef.current = true;
    window.history.replaceState(null, "", resetPasswordPath);
    startLinkCheck(recoveryTokenHash);
  }, [hasRecoveryLink, startLinkCheck]);

  // While the link is checked: only the title and a status text.
  const isCheckingLink =
    hasRecoveryLink &&
    newLinkReason === null &&
    !checkRecoveryLink.isError &&
    !checkRecoveryLink.isSuccess;
  // Each step: 20px under the title (S-06 v1.1 design.html).
  if (isCheckingLink) {
    return (
      <div className="flex flex-col gap-5">
        <PasswordResetTitle titleKey="title" />
        <LoadingText text={translatePasswordReset("checkingLinkText")} />
      </div>
    );
  }

  if (checkRecoveryLink.isSuccess && newLinkReason === null) {
    const { isSecondFactorRequired } = checkRecoveryLink.data;
    // The user has 2FA: the API takes a new password only after the code
    // (SECURITY §4.1, MEMORY D-211). The step stays until a good code; Cancel
    // loads the login page, so nothing else shows in between.
    if (isSecondFactorRequired && !verifyResetSecondFactor.isSuccess) {
      return (
        <SecondFactorCodeStep
          verifySecondFactor={verifyResetSecondFactor}
          onCancelled={() => replaceLocation(loginPath)}
        />
      );
    }
    // The link works: the new-password form. After the code step the focus
    // moves to its first field, because the code field is gone.
    return (
      <div className="flex flex-col gap-5">
        <PasswordResetTitle titleKey="newPasswordTitle" />
        <NewPasswordForm
          onNewLinkNeeded={setNewLinkReason}
          isFocusedWhenShown={isSecondFactorRequired}
        />
      </div>
    );
  }

  // No link, or a link that does not work: the request form. The link
  // alert is the first alert of the form's alert group (MEMORY D-315 P1;
  // design.html `grid gap-4`).
  let linkProblem: LinkProblem | null = newLinkReason;
  if (linkProblem === null && checkRecoveryLink.error !== null) {
    linkProblem =
      checkRecoveryLink.error instanceof RecoveryLinkFailedError
        ? getRecoveryLinkErrorKind(checkRecoveryLink.error.status)
        : "service_unavailable";
  }
  return (
    <div className="flex flex-col gap-5">
      <PasswordResetTitle titleKey="title" />
      <PasswordResetRequestForm
        linkProblemAlert={
          linkProblem !== null && <LinkProblemAlert linkProblem={linkProblem} />
        }
      />
    </div>
  );
}
