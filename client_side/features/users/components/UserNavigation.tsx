"use client";

/**
 * The navigation of the user area (SCREENS §2.1, UI_DESIGN §7.2, TASKS
 * T-458): a bar under the site header from 768px, a bar at the bottom of
 * the window below it. A basic part (SCREENS §2.4) until the final design
 * round; its places and states are in app/globals.css (`user-navigation`).
 */
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { useRef } from "react";

import { useBottomNavigationHeight } from "@/features/users/hooks/useBottomNavigationHeight";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import {
  isUserNavigationItemOpen,
  pathsWithoutUserNavigation,
  userNavigationItems,
} from "@/features/users/user-navigation";
import { cn } from "@/lib/class-name-merge";

/**
 * The navigation, or nothing on a page without it. It stands in the layout
 * of the user area, so it stays the same element when the page changes.
 *
 * @returns The navigation landmark or null.
 */
export function UserNavigation() {
  const pathname = usePathname();
  if (pathsWithoutUserNavigation.includes(pathname)) {
    return null;
  }
  return <UserNavigationBar pathname={pathname} />;
}

/**
 * The bar with one link per page. The item of the open page has
 * `aria-current="page"`, a heavier text, a fill and a short line.
 *
 * @param props - The component props.
 * @param props.pathname - The path of the open page.
 * @returns The navigation landmark.
 */
function UserNavigationBar({ pathname }: { pathname: string }) {
  const translateUserNavigation = useTranslations("userNavigation");
  const isAdmin = useOwnAccount(false).data?.role === "admin";
  const navigationRef = useRef<HTMLElement>(null);
  useBottomNavigationHeight(navigationRef);

  // The API checks the admin role again; this only hides the link.
  const shownItems = userNavigationItems.filter(
    ({ isOnlyForAdmins }) => isOnlyForAdmins !== true || isAdmin,
  );

  return (
    <nav
      ref={navigationRef}
      aria-label={translateUserNavigation("navigationLabel")}
      data-slot="user-navigation"
      className="user-navigation"
    >
      {/* Safari drops the list role of a list without bullets. */}
      <ul role="list">
        {shownItems.map(({ path, messageKey, icon: PageIcon }) => {
          const isOpenItem = isUserNavigationItemOpen(path, pathname);
          return (
            <li key={path}>
              <Link
                href={path}
                aria-current={isOpenItem ? "page" : undefined}
                className={cn(
                  "navigation-link text-body",
                  isOpenItem ? "font-medium" : "font-normal",
                )}
              >
                <PageIcon aria-hidden="true" />
                <span>{translateUserNavigation(messageKey)}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
