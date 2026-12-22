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
import { useEffect, useState, type ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import { StatusSheet } from "@/components/ui/StatusSheet";
import { UserPage } from "@/components/ui/UserPage";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { getUserRouteDecision } from "@/features/users/user-route-guard";
import { useApiErrorText } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import {
  buildLoginPathForProtectedPage,
  isAccountDeletedError,
  isEndedSessionError,
} from "@/lib/session-end";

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
  const { status } = useAuthSession();
  const ownAccountQuery = useOwnAccount();
  // Set during render when the status becomes `authenticated` (React's
  // pattern for storing information from earlier renders).
  const [hasBeenAuthenticated, setHasBeenAuthenticated] = useState(
    status === "authenticated",
  );
  if (status === "authenticated" && !hasBeenAuthenticated) {
    setHasBeenAuthenticated(true);
  }
  // The last error of `GET /me`, set the same way: TanStack Query drops
  // the error as soon as the request starts again.
  const [lastOwnAccountError, setLastOwnAccountError] = useState(
    ownAccountQuery.error,
  );
  if (
    ownAccountQuery.error !== null &&
    ownAccountQuery.error !== lastOwnAccountError
  ) {
    setLastOwnAccountError(ownAccountQuery.error);
  }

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

  // While the account loads again, the last error stays, so the button
  // stays in the page and keeps the focus (S-08 v1.3 spec.md §3).
  const isLoadingAccount = ownAccountQuery.fetchStatus !== "idle";
  const ownAccountError =
    ownAccountQuery.error ?? (isLoadingAccount ? lastOwnAccountError : null);

  // A 401 or a deleted account ends the session in ExpiredSessionHandler,
  // so only the other errors show here.
  const isErrorShown =
    decisionKind === "wait" &&
    status === "authenticated" &&
    ownAccountError !== null &&
    !isEndedSessionError(ownAccountError) &&
    !isAccountDeletedError(ownAccountError);

  return (
    <UserPage>
      <StatusSheet>
        {isErrorShown ? (
          <>
            <Alert variant="error">
              <AlertTitle>{translateUserRouteGuard("errorTitle")}</AlertTitle>
              {/* A new element for each error, so a screen reader also
                  reads the same error a second time. */}
              <AlertDescription key={ownAccountQuery.errorUpdateCount}>
                {getApiErrorText(ownAccountError)}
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
                  isLoading={isLoadingAccount}
                  onClick={() => void ownAccountQuery.refetch()}
                >
                  {!isLoadingAccount && (
                    <RotateCw aria-hidden="true" data-icon="inline-start" />
                  )}
                  {translateUserRouteGuard("retryButton")}
                </Button>
              </div>
            </Alert>
            {/* Always there with the alert, so a screen reader hears that
                the account loads again. */}
            <p role="status" className="sr-only">
              {isLoadingAccount && translateUserRouteGuard("loadingText")}
            </p>
          </>
        ) : (
          <LoadingText text={translateUserRouteGuard("loadingText")} />
        )}
      </StatusSheet>
    </UserPage>
  );
}
