/**
 * Layout of the admin pages (SCREENS S-16, UI_DESIGN §7.3, MEMORY D-293):
 * UserRouteGuard handles the login and the profile completion, then
 * AdminRouteGuard the role and the admin access check. The page shows
 * beside the admin navigation.
 */
import type { ReactNode } from "react";

import { AdminNavigation } from "@/features/admin/components/AdminNavigation";
import { AdminRouteGuard } from "@/features/admin/components/AdminRouteGuard";
import { UserRouteGuard } from "@/features/users/components/UserRouteGuard";

/**
 * The frame around every admin page.
 *
 * @param props - Layout props from Next.js.
 * @param props.children - The admin page, for example the authorities page.
 * @returns The page with the admin navigation inside both guards.
 */
export default function AdminLayout({ children }: { children: ReactNode }) {
  return (
    <UserRouteGuard>
      <AdminRouteGuard>
        <div className="flex flex-col gap-8 md:flex-row">
          <AdminNavigation />
          <div className="min-w-0 flex-1">{children}</div>
        </div>
      </AdminRouteGuard>
    </UserRouteGuard>
  );
}
