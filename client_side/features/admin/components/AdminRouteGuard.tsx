"use client";

/**
 * Guards the admin pages (SCREENS S-16, MEMORY D-293): a user who is not an
 * admin goes to the home page, and an admin page shows only after the first
 * admin request succeeds. It runs inside UserRouteGuard. It only leads the
 * user; the API checks every admin request (API_DESIGN §2.2).
 */
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useRef, type ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import { getAdminRouteDecision } from "@/features/admin/admin-route-guard";
import { AdminSessionExpired } from "@/features/admin/components/AdminSessionExpired";
import { AdminTwoFactorSetup } from "@/features/admin/components/AdminTwoFactorSetup";
import { useAdminAccessCheck } from "@/features/admin/hooks/useAdminAccessCheck";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { useApiErrorText } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { buildLoginPathForProtectedPage } from "@/lib/session-end";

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

  const adminRouteDecision = getAdminRouteDecision({
    authSessionStatus: status,
    ownAccount: ownAccountQuery.data,
    accessCheckStatus: adminAccessCheckQuery.status,
    accessCheckError: adminAccessCheckQuery.error,
  });
  const decisionKind = adminRouteDecision.kind;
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
    void adminAccessCheckQuery.refetch();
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

  if (adminRouteDecision.kind === "error") {
    return (
      <div className="flex flex-col items-start gap-4">
        <Alert variant="error">
          <AlertTitle>{translateAdminRouteGuard("errorTitle")}</AlertTitle>
          <AlertDescription>
            {getApiErrorText(adminRouteDecision.error)}
          </AlertDescription>
        </Alert>
        <Button
          type="button"
          onClick={() => void adminAccessCheckQuery.refetch()}
        >
          {translateAdminRouteGuard("retryButton")}
        </Button>
      </div>
    );
  }

  return <LoadingText text={translateAdminRouteGuard("loadingText")} />;
}
