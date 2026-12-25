/**
 * Verification code page `/verify-code` (SCREENS S-05).
 */
import type { Metadata } from "next";

import { AuthFrame } from "@/features/users/components/AuthFrame";
import { VerificationCodeForm } from "@/features/users/components/VerificationCodeForm";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

/**
 * Page title of the verification code page, in the UI language of the
 * request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("verificationCode");
}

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
