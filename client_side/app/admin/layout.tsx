/**
 * Layout of the admin pages (SCREENS S-16, UI_DESIGN §7.3, MEMORY D-293):
 * UserRouteGuard handles the login and the profile completion, then
 * AdminRouteGuard the role and the admin access check. The page shows
 * beside the admin navigation.
 */
import type { ReactNode } from "react";

import { UserPage } from "@/components/ui/UserPage";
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
        <UserPage>
          <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 md:grid-cols-[248px_minmax(0,1fr)] md:gap-8 lg:gap-10">
            <AdminNavigation />
            <div data-slot="admin-page">{children}</div>
          </div>
        </UserPage>
      </AdminRouteGuard>
    </UserRouteGuard>
  );
}
