/**
 * Layout of the user pages (SCREENS §1.1, MEMORY D-237): every page in
 * this group shows only through UserRouteGuard.
 */
import type { ReactNode } from "react";

import { UserRouteGuard } from "@/features/users/components/UserRouteGuard";

/**
 * The frame around every user page.
 *
 * @param props - Layout props from Next.js.
 * @param props.children - The user page, for example the home page.
 * @returns The page inside the route guard.
 */
export default function UserLayout({ children }: { children: ReactNode }) {
  return <UserRouteGuard>{children}</UserRouteGuard>;
}
