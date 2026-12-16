/**
 * Profile completion page `/complete-profile` (SCREENS S-08). For now only
 * the title; the address form comes with T-105.
 */
import { useTranslations } from "next-intl";

/**
 * The page for a verified account without a complete profile.
 *
 * @returns The page content.
 */
export default function CompleteProfilePage() {
  const translateCompleteProfile = useTranslations("completeProfile");
  return (
    <h1 className="text-h1 text-foreground">
      {translateCompleteProfile("title")}
    </h1>
  );
}
