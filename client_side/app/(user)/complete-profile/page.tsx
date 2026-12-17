/**
 * Profile completion page `/complete-profile` (SCREENS S-08): the address
 * form of a new account.
 */
import { ProfileCompletionForm } from "@/features/profile/components/ProfileCompletionForm";

// The guard in app/(user)/layout.tsx shows this page only after the
// browser knows the account, so a navigation here cannot be instant
// (MEMORY D-237).
export const instant = false;

/**
 * The page for a verified account without a complete profile.
 *
 * @returns The page content.
 */
export default function CompleteProfilePage() {
  return <ProfileCompletionForm />;
}
