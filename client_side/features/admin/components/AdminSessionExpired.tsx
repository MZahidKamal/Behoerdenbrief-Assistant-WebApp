"use client";

/**
 * The answer to `403 admin_session_expired` (SCREENS S-16; SECURITY §4.2):
 * the admin session started 8 hours ago or earlier, so the admin must log
 * in again. It uses only Design System v1.1 parts; its own look comes
 * later.
 */
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { signOutForNewAdminLogin } from "@/features/admin/admin-session-end";

/**
 * Say that the admin session ended, with a button that logs out, so
 * ExpiredSessionHandler leads to the login page.
 *
 * @returns The alert and the "Log in again" button.
 */
export function AdminSessionExpired() {
  const translateAdminRouteGuard = useTranslations("adminRouteGuard");
  const [isSigningOut, setIsSigningOut] = useState(false);

  async function logInAgain() {
    setIsSigningOut(true);
    try {
      await signOutForNewAdminLogin();
    } catch {
      // The session could not be removed (for example blocked storage), so
      // the page stays, and the admin can press the button again.
      setIsSigningOut(false);
    }
  }

  return (
    <div className="flex flex-col items-start gap-4">
      <Alert variant="error">
        <AlertTitle>{translateAdminRouteGuard("sessionExpiredTitle")}</AlertTitle>
        <AlertDescription>
          {translateAdminRouteGuard("sessionExpiredText")}
        </AlertDescription>
      </Alert>
      <Button
        type="button"
        isLoading={isSigningOut}
        onClick={() => void logInAgain()}
      >
        {translateAdminRouteGuard("logInAgainButton")}
      </Button>
    </div>
  );
}
