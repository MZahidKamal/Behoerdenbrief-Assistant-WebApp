"use client";

/**
 * The navigation of the admin area (UI_DESIGN §7.3, MEMORY D-293): a visible
 * "Admin" label, a link to each admin page and a link back to the user area.
 * It is the rail of S-16 v1.3 spec.md §2.2: above the page on a phone,
 * beside it from 768px, where it stays in view while the page scrolls.
 */
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/Badge";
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
      data-slot="admin-rail"
      className="admin-rail"
    >
      <Badge variant="info" className="mx-1.5 mt-0.5 mb-1 justify-self-start">
        {translateAdminNavigation("adminLabel")}
      </Badge>
      {/* Safari drops the list role of a list without bullets. */}
      <ul role="list" className="grid gap-0.5">
        {adminNavigationItems.map(({ path, messageKey, icon: PageIcon }) => {
          const isOpenPage = pathname === path;
          return (
            <li key={path}>
              <Link
                href={path}
                aria-current={isOpenPage ? "page" : undefined}
                className={cn(
                  "admin-rail-link text-body",
                  isOpenPage ? "font-medium" : "font-normal",
                )}
              >
                <PageIcon aria-hidden="true" />
                <span>{translateAdminNavigation(messageKey)}</span>
              </Link>
            </li>
          );
        })}
      </ul>
      <Link
        href={dashboardPath}
        className="admin-rail-link admin-rail-back-link text-body font-normal"
      >
        <ArrowLeft aria-hidden="true" />
        <span>{translateAdminNavigation("userAreaLink")}</span>
      </Link>
    </nav>
  );
}
