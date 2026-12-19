"use client";

/**
 * The navigation of the admin area (UI_DESIGN §7.3, MEMORY D-293): a visible
 * "Admin" label, a link to each admin page and a link back to the user area.
 * It uses only Design System v1.1 parts (Badge, `linkClassName`); the
 * sidebar of SCREENS §2.1 comes with the app shell.
 */
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/Badge";
import { linkClassName } from "@/components/ui/button";
import { adminNavigationItems } from "@/features/admin/admin-paths";
import { dashboardPath } from "@/features/users/login-redirect";
import { cn } from "@/lib/class-name-merge";

/**
 * Show the admin navigation; the link of the open page is marked with
 * `aria-current="page"`.
 *
 * @returns The navigation landmark.
 */
export function AdminNavigation() {
  const translateAdminNavigation = useTranslations("adminNavigation");
  const pathname = usePathname();

  return (
    <nav
      aria-label={translateAdminNavigation("navigationLabel")}
      className="flex flex-col items-start gap-4 md:w-56 md:shrink-0"
    >
      <Badge variant="info">{translateAdminNavigation("adminLabel")}</Badge>
      <ul className="flex flex-col gap-2">
        {adminNavigationItems.map((adminNavigationItem) => {
          const isOpenPage = pathname === adminNavigationItem.path;
          return (
            <li key={adminNavigationItem.path}>
              <Link
                href={adminNavigationItem.path}
                aria-current={isOpenPage ? "page" : undefined}
                className={cn("text-body", linkClassName, isOpenPage && "font-semibold")}
              >
                {translateAdminNavigation(adminNavigationItem.messageKey)}
              </Link>
            </li>
          );
        })}
      </ul>
      <Link href={dashboardPath} className={cn("text-body", linkClassName)}>
        {translateAdminNavigation("userAreaLink")}
      </Link>
    </nav>
  );
}
