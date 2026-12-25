/**
 * Layout of the user pages (SCREENS §1.1, MEMORY D-237): every page in
 * this group shows only through UserRouteGuard. A read-only account sees its
 * banner above the page (SCREENS §2.2).
 */
import type { ReactNode } from "react";

import { ReadOnlyBanner } from "@/features/billing/components/ReadOnlyBanner";
import { UserRouteGuard } from "@/features/users/components/UserRouteGuard";

/**
 * The frame around every user page.
 *
 * @param props - Layout props from Next.js.
 * @param props.children - The user page, for example the home page.
 * @returns The banner and the page inside the route guard.
 */
export default function UserLayout({ children }: { children: ReactNode }) {
  return (
    <UserRouteGuard>
      <ReadOnlyBanner />
      {children}
    </UserRouteGuard>
  );
}
