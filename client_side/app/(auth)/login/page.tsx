/**
 * Login page `/login` (SCREENS S-03).
 */
import type { Metadata } from "next";

import { AuthFrame } from "@/features/users/components/AuthFrame";
import { LoggedInUserRedirect } from "@/features/users/components/LoggedInUserRedirect";
import { LoginForm } from "@/features/users/components/LoginForm";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

/**
 * Page title of the login page, in the UI language of the request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("login");
}

/**
 * The login page: the login form inside the auth frame. A user who opens
 * it while logged in goes on to `/dashboard` (SCREENS §1.1) and sees no
 * part of the frame (MEMORY D-237).
 *
 * @returns The page content.
 */
export default function LoginPage() {
  return (
    <LoggedInUserRedirect>
      <AuthFrame>
        <LoginForm />
      </AuthFrame>
    </LoggedInUserRedirect>
  );
}
