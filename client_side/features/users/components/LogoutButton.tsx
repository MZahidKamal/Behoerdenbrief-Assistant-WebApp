"use client";

/**
 * The Logout button in the site header (SECURITY §4.2, MEMORY D-234). It
 * shows only while a user is logged in.
 */
import { LogOut } from "lucide-react";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import { useLogOut } from "@/features/users/hooks/useLogOut";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/**
 * The Logout button. After the logout, ExpiredSessionHandler leads to the
 * login page.
 *
 * @returns The button, or nothing when no user is logged in.
 */
export function LogoutButton() {
  const translateLogout = useTranslations("logout");
  const { status } = useAuthSession();
  const logOut = useLogOut();

  if (status !== "authenticated") {
    return null;
  }

  return (
    <div className="flex items-center gap-2">
      {/* Only a thrown logout error shows; the header has no room for an
          Alert box. */}
      {logOut.isError && (
        <p role="alert" className="text-small text-destructive">
          {translateLogout("errorText")}
        </p>
      )}
      <Button
        type="button"
        variant="ghost"
        isLoading={logOut.isPending}
        onClick={() => logOut.mutate()}
      >
        <LogOut aria-hidden="true" />
        {translateLogout("button")}
      </Button>
    </div>
  );
}
