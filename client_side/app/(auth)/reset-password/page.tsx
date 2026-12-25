/**
 * Password reset page `/reset-password` (SCREENS S-06).
 */
import type { Metadata } from "next";

import { AuthFrame } from "@/features/users/components/AuthFrame";
import { PasswordResetFlow } from "@/features/users/components/PasswordResetFlow";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

/**
 * Page title of the password reset page, in the UI language of the
 * request. The steps share one route, so they share this title.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("passwordReset");
}

/**
 * The password reset page: the request form, or the new-password form
 * when the page is opened from the reset link, inside the auth frame.
 *
 * @returns The page content.
 */
export default function ResetPasswordPage() {
  return (
    <AuthFrame>
      <PasswordResetFlow />
    </AuthFrame>
  );
}
