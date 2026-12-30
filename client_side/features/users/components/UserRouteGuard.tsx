"use client";

/**
 * Guards the user pages (SCREENS §1.1, MEMORY D-237): a logged-out user
 * goes to the login page, a verified account without a complete profile
 * goes to profile completion, and a page shows only after `GET /me`. It
 * only leads the user; the API checks every request (API_DESIGN §2.2).
 */
import { RotateCw } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import { StatusSheet } from "@/components/ui/StatusSheet";
import { UserPage } from "@/components/ui/UserPage";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { getUserRouteDecision } from "@/features/users/user-route-guard";
import { useApiErrorText } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { SessionUnavailableError } from "@/lib/fresh-access-token";
import {
  buildLoginPathForProtectedPage,
  isAccountDeletedError,
  isEndedSessionError,
  isSecondFactorMissingError,
} from "@/lib/session-end";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

// The error of the status `session_unavailable`; the status has none itself.
const sessionUnavailableError = new SessionUnavailableError();

/** Props of the UserRouteGuard component. */
export type UserRouteGuardProps = {
  /** The user page. */
  children: ReactNode;
};

/**
 * Shows a user page only to the right account, and leads everybody else
 * to the right page with `router.replace`.
 *
 * @param props - The component props.
 * @param props.children - The user page.
 * @returns The page, a loading text, or an error with a retry button.
 */
export function UserRouteGuard({ children }: UserRouteGuardProps) {
  const translateUserRouteGuard = useTranslations("userRouteGuard");
  const getApiErrorText = useApiErrorText();
  const router = useRouter();
  // The layout keeps this component on navigation, so the path is read
  // with a hook, and every new path is checked again.
  const pathname = usePathname();
  const { status, hasLogoutFailed, retrySession } = useAuthSession();
  const [isRetryingSession, setIsRetryingSession] = useState(false);
  const isRetryingSessionReference = useRef(false);
  const [sessionRetryCount, setSessionRetryCount] = useState(0);
  const ownAccountQuery = useOwnAccount();
  // Set during render when the status becomes `authenticated` (React's
  // pattern for storing information from earlier renders).
  const [hasBeenAuthenticated, setHasBeenAuthenticated] = useState(
    status === "authenticated",
  );
  if (status === "authenticated" && !hasBeenAuthenticated) {
    setHasBeenAuthenticated(true);
  }
  // While the account loads again, the last error stays, so the button
  // stays in the page and keeps the focus (S-08 v1.3 spec.md §3).
  const {
    error: ownAccountError,
    isRequestRunning: isLoadingAccount,
    errorCount: ownAccountErrorCount,
    retry: loadAccountAgain,
  } = useQueryErrorWithRetry(ownAccountQuery);

  const userRouteDecision = getUserRouteDecision({
    status,
    hasBeenAuthenticated,
    ownAccount: ownAccountQuery.data,
    pathname,
  });
  const decisionKind = userRouteDecision.kind;
  const redirectPath =
    userRouteDecision.kind === "redirect" ? userRouteDecision.path : null;

  // The next page replaces this one in the history, so "Back" does not
  // open the guarded page again.
  useEffect(() => {
    if (decisionKind === "login") {
      router.replace(buildLoginPathForProtectedPage(window.location));
    } else if (redirectPath !== null) {
      router.replace(redirectPath);
    }
  }, [decisionKind, redirectPath, pathname, router]);

  if (decisionKind === "show") {
    return children;
  }

  // After a 401, a deleted account or a missing 2FA step,
  // ExpiredSessionHandler leads the user, so only the other errors show here.
  // After a logout that the browser refused nobody leads any more, and every
  // error shows, or the page would wait for ever.
  const isAccountErrorShown =
    decisionKind === "wait" &&
    status === "authenticated" &&
    ownAccountError !== null &&
    (hasLogoutFailed ||
      (!isEndedSessionError(ownAccountError) &&
        !isAccountDeletedError(ownAccountError) &&
        !isSecondFactorMissingError(ownAccountError)));

  // Without a fresh token the account cannot load at all. The button then
  // refreshes the session, and the account loads by itself after that.
  const isSessionErrorShown = status === "session_unavailable";
  const shownError = isSessionErrorShown
    ? sessionUnavailableError
    : isAccountErrorShown
      ? ownAccountError
      : null;
  const isRetryRunning = isSessionErrorShown
    ? isRetryingSession
    : isLoadingAccount;

  async function refreshSessionAgain() {
    // The state is one render late, so a second quick click would pass it.
    if (isRetryingSessionReference.current) {
      return;
    }
    isRetryingSessionReference.current = true;
    setIsRetryingSession(true);
    await retrySession();
    isRetryingSessionReference.current = false;
    setIsRetryingSession(false);
    setSessionRetryCount((retryCount) => retryCount + 1);
  }

  return (
    <UserPage>
      <StatusSheet>
        {shownError !== null ? (
          <>
            <Alert variant="error">
              <AlertTitle>{translateUserRouteGuard("errorTitle")}</AlertTitle>
              {/* A new element for each error, so a screen reader also
                  reads the same error a second time. */}
              <AlertDescription key={ownAccountErrorCount + sessionRetryCount}>
                {getApiErrorText(shownError)}
              </AlertDescription>
              {/* 10px under the text (design.html). A busy button starts
                  no second request. It still takes the mouse, or a second
                  click would land behind it and remove the focus. */}
              <div className="col-start-2 pt-[7px]">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="data-disabled:pointer-events-auto"
                  isLoading={isRetryRunning}
                  onClick={
                    isSessionErrorShown ? refreshSessionAgain : loadAccountAgain
                  }
                >
                  {!isRetryRunning && (
                    <RotateCw aria-hidden="true" data-icon="inline-start" />
                  )}
                  {translateUserRouteGuard("retryButton")}
                </Button>
              </div>
            </Alert>
            {/* Always there with the alert, so a screen reader hears that
                the account loads again. */}
            <p role="status" className="sr-only">
              {isRetryRunning && translateUserRouteGuard("loadingText")}
            </p>
          </>
        ) : (
          // After the end of a session, ExpiredSessionHandler leads to the
          // login page, but the logout request may still run (MEMORY D-351).
          <LoadingText
            text={translateUserRouteGuard(
              status === "logging_out" ||
                (status === "unauthenticated" && hasBeenAuthenticated)
                ? "loggingOutText"
                : "loadingText",
            )}
          />
        )}
      </StatusSheet>
    </UserPage>
  );
}
