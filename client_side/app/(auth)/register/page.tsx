/**
 * Register page `/register` (SCREENS S-04).
 */
import type { Metadata } from "next";

import { AuthFrame } from "@/features/users/components/AuthFrame";
import { LoggedInUserRedirect } from "@/features/users/components/LoggedInUserRedirect";
import { RegistrationForm } from "@/features/users/components/RegistrationForm";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

/**
 * Page title of the register page, in the UI language of the request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("registration");
}

/**
 * The register page: the registration form inside the auth frame. A user
 * who opens it while logged in goes on to `/dashboard` (SCREENS §1.1) and
 * sees no part of the frame (MEMORY D-237).
 *
 * @returns The page content.
 */
export default function RegisterPage() {
  return (
    <LoggedInUserRedirect>
      <AuthFrame>
        <RegistrationForm />
      </AuthFrame>
    </LoggedInUserRedirect>
  );
}
