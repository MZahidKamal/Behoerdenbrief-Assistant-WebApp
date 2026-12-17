/**
 * Home page `/dashboard` (SCREENS S-09). For now only the title; the
 * cards come with later tasks (T-210, T-211).
 */
import { useTranslations } from "next-intl";

// The guard in app/(user)/layout.tsx shows this page only after the
// browser knows the account, so a navigation here cannot be instant
// (MEMORY D-237).
export const instant = false;

/**
 * The home page of a logged-in user with a complete profile.
 *
 * @returns The page content.
 */
export default function DashboardPage() {
  const translateDashboard = useTranslations("dashboard");
  return <h1 className="text-h1 text-foreground">{translateDashboard("title")}</h1>;
}
