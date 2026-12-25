"use client";

/**
 * Guards the admin pages (SCREENS S-16, MEMORY D-293): a user who is not an
 * admin goes to the home page, and an admin page shows only after the first
 * admin request succeeds. It runs inside UserRouteGuard. It only leads the
 * user; the API checks every admin request (API_DESIGN §2.2).
 */
import { RotateCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useRef, type ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import { StatusSheet } from "@/components/ui/StatusSheet";
import { UserPage } from "@/components/ui/UserPage";
import { getAdminRouteDecision } from "@/features/admin/admin-route-guard";
import { AdminSessionExpired } from "@/features/admin/components/AdminSessionExpired";
import { AdminTwoFactorSetup } from "@/features/admin/components/AdminTwoFactorSetup";
import { useAdminAccessCheck } from "@/features/admin/hooks/useAdminAccessCheck";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { useApiErrorText } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { buildLoginPathForProtectedPage } from "@/lib/session-end";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

/** Props of the AdminRouteGuard component. */
export type AdminRouteGuardProps = {
  /** The admin page. */
  children: ReactNode;
};

/**
 * Shows an admin page only to an admin whom the API lets in. A user who is
 * not an admin goes to the home page, and a session that waits for its
 * 2FA code goes to the login page, both with `router.replace`. Without
 * 2FA the admin turns it on here; after 8 hours the admin logs in again.
 *
 * @param props - The component props.
 * @param props.children - The admin page.
 * @returns The page, a loading text, the 2FA setup, or an alert.
 */
export function AdminRouteGuard({ children }: AdminRouteGuardProps) {
  const translateAdminRouteGuard = useTranslations("adminRouteGuard");
  const getApiErrorText = useApiErrorText();
  const router = useRouter();
  const { status } = useAuthSession();
  const ownAccountQuery = useOwnAccount();
  const adminAccessCheckQuery = useAdminAccessCheck(
    ownAccountQuery.data?.role === "admin",
  );
  // The shown admin page, and whether its title takes the focus once the
  // page replaces the 2FA setup.
  const adminPageRef = useRef<HTMLDivElement>(null);
  const isPageTitleFocusPendingRef = useRef(false);

  const {
    error: shownAccessCheckError,
    isRequestRunning: isCheckingAccess,
    errorCount: accessCheckErrorCount,
    retry: checkAccessAgain,
  } = useQueryErrorWithRetry(adminAccessCheckQuery);

  const adminRouteDecision = getAdminRouteDecision({
    authSessionStatus: status,
    ownAccount: ownAccountQuery.data,
    accessCheckStatus: adminAccessCheckQuery.status,
    accessCheckError: adminAccessCheckQuery.error,
    hasEarlierAnswer: adminAccessCheckQuery.data !== undefined,
  });
  const decisionKind = adminRouteDecision.kind;
  // While the check runs again, the last error keeps its alert, if it is
  // one with an alert. It decides nothing else: the page, the 2FA setup
  // and the redirects follow only the real answer above.
  const shownErrorDecision =
    adminRouteDecision.kind === "wait" && shownAccessCheckError !== null
      ? getAdminRouteDecision({
          authSessionStatus: status,
          ownAccount: ownAccountQuery.data,
          accessCheckStatus: "error",
          accessCheckError: shownAccessCheckError,
          hasEarlierAnswer: false,
        })
      : adminRouteDecision;
  const redirectPath =
    adminRouteDecision.kind === "redirect" ? adminRouteDecision.path : null;

  // The next page replaces this one in the history, so "Back" does not
  // open the admin page again. The login page asks for the 2FA code and
  // comes back to this page with `next` (MEMORY D-292).
  useEffect(() => {
    if (decisionKind === "login") {
      router.replace(buildLoginPathForProtectedPage(window.location));
    } else if (redirectPath !== null) {
      router.replace(redirectPath);
    }
  }, [decisionKind, redirectPath, router]);

  // After the 2FA setup the admin page replaces the setup, so the focus
  // moves to the page title instead of staying on a removed element.
  useEffect(() => {
    if (decisionKind !== "show" || !isPageTitleFocusPendingRef.current) {
      return;
    }
    isPageTitleFocusPendingRef.current = false;
    const pageTitleElement = adminPageRef.current?.querySelector("h1");
    if (pageTitleElement === null || pageTitleElement === undefined) {
      return;
    }
    pageTitleElement.tabIndex = -1;
    pageTitleElement.focus();
  }, [decisionKind]);

  // The session is at level `aal2` now, so the access check runs again.
  function showAdminPageAfterTwoFactorSetup() {
    isPageTitleFocusPendingRef.current = true;
    checkAccessAgain();
  }

  if (adminRouteDecision.kind === "show") {
    return <div ref={adminPageRef}>{children}</div>;
  }

  if (adminRouteDecision.kind === "setUpTwoFactor") {
    return (
      <AdminTwoFactorSetup
        onTwoFactorTurnedOn={showAdminPageAfterTwoFactorSetup}
      />
    );
  }

  if (adminRouteDecision.kind === "logInAgain") {
    return <AdminSessionExpired />;
  }

  return (
    <UserPage>
      <StatusSheet>
        {shownErrorDecision.kind === "error" ? (
          <div className="flex flex-col gap-5">
            <Alert variant="error">
              <AlertTitle>{translateAdminRouteGuard("errorTitle")}</AlertTitle>
              {/* A new element for each error, so a screen reader also
                  reads the same error a second time. */}
              <AlertDescription key={accessCheckErrorCount}>
                {getApiErrorText(shownErrorDecision.error)}
              </AlertDescription>
            </Alert>
            {/* A busy button starts no second check. It still takes the
                mouse, or a second click would land behind it and remove
                the focus (MEMORY D-322). */}
            <Button
              type="button"
              size="lg"
              className="btn-sweep w-full data-disabled:pointer-events-auto md:w-auto md:self-start"
              isLoading={isCheckingAccess}
              onClick={checkAccessAgain}
            >
              {translateAdminRouteGuard("retryButton")}
              {!isCheckingAccess && (
                <RotateCw aria-hidden="true" data-icon="inline-end" />
              )}
            </Button>
            {/* Always there with the alert, so a screen reader hears that
                the check runs again. */}
            <p role="status" className="sr-only">
              {isCheckingAccess && translateAdminRouteGuard("loadingText")}
            </p>
          </div>
        ) : (
          <LoadingText text={translateAdminRouteGuard("loadingText")} />
        )}
      </StatusSheet>
    </UserPage>
  );
}
