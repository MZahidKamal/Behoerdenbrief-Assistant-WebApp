"use client";

/**
 * The answer to `403 admin_session_expired` (SCREENS S-16; SECURITY §4.2):
 * the admin session started 8 hours ago or earlier, so the admin must log
 * in again. It is the status sheet of S-16 v1.3 spec.md §2.5.
 */
import { Clock, LogIn } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { StatusSheet } from "@/components/ui/StatusSheet";
import { UserPage } from "@/components/ui/UserPage";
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
    <UserPage>
      <StatusSheet>
        {/* The clock mark stands above the alert, beside it from 768px. */}
        <div className="flex flex-col gap-5 md:flex-row md:items-start md:gap-6">
          <span
            aria-hidden="true"
            className="gate-mark gate-mark-amber size-14"
          >
            <Clock className="size-[26px]" />
          </span>
          <div className="flex min-w-0 flex-col gap-5 md:flex-1">
            <Alert variant="error">
              <AlertTitle>
                {translateAdminRouteGuard("sessionExpiredTitle")}
              </AlertTitle>
              <AlertDescription>
                {translateAdminRouteGuard("sessionExpiredText")}
              </AlertDescription>
            </Alert>
            <Button
              type="button"
              size="lg"
              className="btn-sweep w-full md:w-auto md:self-start"
              isLoading={isSigningOut}
              onClick={() => void logInAgain()}
            >
              {translateAdminRouteGuard("logInAgainButton")}
              {!isSigningOut && (
                <LogIn aria-hidden="true" data-icon="inline-end" />
              )}
            </Button>
          </div>
        </div>
      </StatusSheet>
    </UserPage>
  );
}
