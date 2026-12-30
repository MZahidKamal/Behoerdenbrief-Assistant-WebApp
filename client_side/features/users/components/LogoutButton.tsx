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
import { cn } from "@/lib/class-name-merge";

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

  // The clicked button stays with its spinner while the logout runs, so the
  // focus is not lost.
  const isOwnLogoutRunning = status === "logging_out" && logOut.isPending;
  if (status !== "authenticated" && !isOwnLogoutRunning) {
    return null;
  }

  return (
    // The error of a failed logout shows under the header (LogoutArea).
    // Below 768px the button is a square with only the icon (32px, 44px
    // on touch), so the app name has room; the label stays as the
    // accessible name, and while loading the spinner takes the icon's
    // place (site-header v2.1 spec.md §2, TASKS T-439).
    <Button
      type="button"
      variant="ghost"
      size="sm"
      className={cn(
        // Site-header v2.1 spec.md §2 and §5: a 32 px ghost header control
        // without a border, 13 px text and a 14 px icon, --muted-foreground
        // at rest and --foreground on hover; pressed it is --foreground at
        // 10 %.
        "gap-1.5 px-2.5 text-muted-foreground hover:text-foreground",
        "active:bg-foreground/10 md:px-3",
        "max-md:size-8 max-md:min-h-8 max-md:px-0",
        "max-md:pointer-coarse:size-11",
      )}
      isLoading={logOut.isPending}
      onClick={() => logOut.mutate()}
    >
      <LogOut
        aria-hidden="true"
        className="max-md:group-aria-busy/button:hidden"
      />
      <span className="max-md:sr-only">{translateLogout("button")}</span>
    </Button>
  );
}
