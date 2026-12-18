/**
 * Profile page `/profile` (SCREENS S-13): the account card, the personal
 * data card and the security card. The other sections come with their
 * own tasks.
 */
import { useTranslations } from "next-intl";

import { PersonalDataCard } from "@/features/profile/components/PersonalDataCard";
import { ProfileAccountCard } from "@/features/profile/components/ProfileAccountCard";
import { SecurityCard } from "@/features/profile/components/SecurityCard";

// The guard in app/(user)/layout.tsx shows this page only after the
// browser knows the account, so a navigation here cannot be instant
// (MEMORY D-237).
export const instant = false;

/**
 * The profile page of a logged-in user with a complete profile.
 *
 * @returns The page content.
 */
export default function ProfilePage() {
  const translateProfile = useTranslations("profile");
  return (
    <div className="mx-auto flex w-full max-w-160 flex-col gap-6">
      <h1 className="text-h1 text-foreground">{translateProfile("title")}</h1>
      <ProfileAccountCard />
      <PersonalDataCard />
      <SecurityCard />
    </div>
  );
}
