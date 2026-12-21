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

  if (status !== "authenticated") {
    return null;
  }

  return (
    // The error of a failed logout shows under the header (LogoutArea).
    // The padding and the gap follow the site header design (spec.md §3.1).
    // Below 640px the button is a square with only the icon (36px, 44px
    // on touch), so the app name has room; the label stays as the
    // accessible name, and while loading the spinner takes the icon's
    // place (MEMORY D-299).
    <Button
      type="button"
      variant="ghost"
      size="sm"
      className={cn(
        // Site header v2.0 spec.md §2: a 32 px ghost header control
        // without a border, 13 px text and a 14 px icon; pressed it is
        // --foreground at 10 %.
        "gap-1.5 px-2.5 active:bg-foreground/10 md:gap-2 md:px-3",
        "max-sm:size-8 max-sm:min-h-8 max-sm:px-0",
        "max-sm:pointer-coarse:size-11",
      )}
      isLoading={logOut.isPending}
      onClick={() => logOut.mutate()}
    >
      <LogOut
        aria-hidden="true"
        className="max-sm:group-aria-busy/button:hidden"
      />
      <span className="max-sm:sr-only">{translateLogout("button")}</span>
    </Button>
  );
}
