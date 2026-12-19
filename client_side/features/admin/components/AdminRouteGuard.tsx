"use client";

/**
 * Guards the admin pages (SCREENS S-16, MEMORY D-293): a user who is not an
 * admin goes to the home page, and an admin page shows only after the first
 * admin request succeeds. It runs inside UserRouteGuard. It only leads the
 * user; the API checks every admin request (API_DESIGN §2.2).
 */
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, type ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import { getAdminRouteDecision } from "@/features/admin/admin-route-guard";
import { useAdminAccessCheck } from "@/features/admin/hooks/useAdminAccessCheck";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { useApiErrorText } from "@/lib/api";

/** Props of the AdminRouteGuard component. */
export type AdminRouteGuardProps = {
  /** The admin page. */
  children: ReactNode;
};

/**
 * Shows an admin page only to an admin whom the API lets in, and leads a
 * user who is not an admin to the home page with `router.replace`.
 *
 * @param props - The component props.
 * @param props.children - The admin page.
 * @returns The page, a loading text, or an alert.
 */
export function AdminRouteGuard({ children }: AdminRouteGuardProps) {
  const translateAdminRouteGuard = useTranslations("adminRouteGuard");
  const getApiErrorText = useApiErrorText();
  const router = useRouter();
  const ownAccountQuery = useOwnAccount();
  const adminAccessCheckQuery = useAdminAccessCheck(
    ownAccountQuery.data?.role === "admin",
  );

  const adminRouteDecision = getAdminRouteDecision({
    ownAccount: ownAccountQuery.data,
    accessCheckStatus: adminAccessCheckQuery.status,
    accessCheckError: adminAccessCheckQuery.error,
  });
  const redirectPath =
    adminRouteDecision.kind === "redirect" ? adminRouteDecision.path : null;

  // The next page replaces this one in the history, so "Back" does not
  // open the admin page again.
  useEffect(() => {
    if (redirectPath !== null) {
      router.replace(redirectPath);
    }
  }, [redirectPath, router]);

  if (adminRouteDecision.kind === "show") {
    return children;
  }

  // No admin access yet: T-118 replaces this alert with the 2FA page and
  // the new login (MEMORY D-293).
  if (adminRouteDecision.kind === "refused") {
    return (
      <Alert variant="error">
        <AlertTitle>{translateAdminRouteGuard("refusedTitle")}</AlertTitle>
        <AlertDescription>
          {getApiErrorText(adminRouteDecision.error)}
        </AlertDescription>
      </Alert>
    );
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
