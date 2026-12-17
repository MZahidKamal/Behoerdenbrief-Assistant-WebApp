/**
 * Password reset page `/reset-password` (SCREENS S-06).
 */
import { AuthFrame } from "@/features/users/components/AuthFrame";
import { PasswordResetFlow } from "@/features/users/components/PasswordResetFlow";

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
