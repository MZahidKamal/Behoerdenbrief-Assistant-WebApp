/**
 * Verification code page `/verify-code` (SCREENS S-05).
 */
import { AuthFrame } from "@/features/users/components/AuthFrame";
import { VerificationCodeForm } from "@/features/users/components/VerificationCodeForm";

/**
 * The verification code page: the code form inside the auth frame.
 *
 * @returns The page content.
 */
export default function VerifyCodePage() {
  return (
    <AuthFrame>
      <VerificationCodeForm />
    </AuthFrame>
  );
}
