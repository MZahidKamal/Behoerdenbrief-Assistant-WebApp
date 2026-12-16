/**
 * Layout of the auth pages. Each page renders its own AuthFrame, so the
 * login and register pages can hide the whole frame until the login
 * status is known (MEMORY D-237).
 */
import type { ReactNode } from "react";

/**
 * Passes the auth page through unchanged.
 *
 * @param props - Layout props from Next.js.
 * @param props.children - The auth page, for example the register page.
 * @returns The auth page.
 */
export default function AuthLayout({ children }: { children: ReactNode }) {
  return children;
}
