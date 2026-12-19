"use client";

/**
 * The Logout button in the site header (SECURITY §4.2, MEMORY D-234). It
 * shows only while a user is logged in.
 */
import { LogOut } from "lucide-react";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import { useLogOutMutation } from "@/features/users/components/LogoutArea";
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
  const logOut = useLogOutMutation();

  if (status !== "authenticated") {
    return null;
  }

  return (
    // The error of a failed logout shows under the header (LogoutArea).
    // The padding and the gap follow the site header design (spec.md §3.1).
    <Button
      type="button"
      variant="ghost"
      className="gap-1.5 px-2.5 md:gap-2 md:px-3"
      isLoading={logOut.isPending}
      onClick={() => logOut.mutate()}
    >
      <LogOut aria-hidden="true" />
      {translateLogout("button")}
    </Button>
  );
}
