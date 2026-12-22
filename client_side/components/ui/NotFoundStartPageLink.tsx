"use client";

/**
 * The link of the not-found page (S-25 v2.1 spec.md). It is a Client
 * Component only for its target; the page around it stays a Server
 * Component (MEMORY D-235), and the text comes in as children.
 */
import Link from "next/link";
import type { ReactNode } from "react";

import { buttonVariants } from "@/components/ui/button";
import { dashboardPath } from "@/features/users/login-redirect";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { cn } from "@/lib/class-name-merge";
import { loginPath } from "@/lib/session-end";

/** Props of {@link NotFoundStartPageLink}. */
type NotFoundStartPageLinkProps = {
  /** The link text and its icon, rendered on the server. */
  children: ReactNode;
};

/**
 * The link to the start page of the user: `/dashboard` when the session is
 * known as logged in, else `/login` (also while the session loads, and
 * while a login waits for its 2FA code).
 *
 * @param props - See {@link NotFoundStartPageLinkProps}.
 * @returns The link in the look of the main button.
 */
export function NotFoundStartPageLink({ children }: NotFoundStartPageLinkProps) {
  const { status } = useAuthSession();

  return (
    <Link
      href={status === "authenticated" ? dashboardPath : loginPath}
      className={cn(
        buttonVariants({ size: "lg" }),
        "btn-sweep mt-2 w-full no-underline md:w-auto md:self-start",
      )}
    >
      {children}
    </Link>
  );
}
