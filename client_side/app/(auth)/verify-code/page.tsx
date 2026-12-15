/**
 * Verification code page `/verify-code` (SCREENS S-05).
 */
import { VerificationCodeForm } from "@/features/users/components/VerificationCodeForm";

/**
 * The verification code page: the code form inside the auth layout.
 *
 * @returns The page content.
 */
export default function VerifyCodePage() {
  return <VerificationCodeForm />;
}
