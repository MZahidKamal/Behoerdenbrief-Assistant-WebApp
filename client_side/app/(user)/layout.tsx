/**
 * Layout of the user pages (SCREENS §1.1, MEMORY D-237): every page in
 * this group shows only through UserRouteGuard, under the navigation of the
 * user area (SCREENS §2.1). A read-only account sees its banner between them
 * (SCREENS §2.2).
 */
import type { ReactNode } from "react";

import { ReadOnlyBanner } from "@/features/billing/components/ReadOnlyBanner";
import { UserNavigation } from "@/features/users/components/UserNavigation";
import { UserRouteGuard } from "@/features/users/components/UserRouteGuard";

/**
 * The frame around every user page.
 *
 * @param props - Layout props from Next.js.
 * @param props.children - The user page, for example the home page.
 * @returns The navigation, the banner and the page inside the route guard.
 */
export default function UserLayout({ children }: { children: ReactNode }) {
  return (
    <UserRouteGuard>
      <UserNavigation />
      <ReadOnlyBanner />
      {children}
    </UserRouteGuard>
  );
}
