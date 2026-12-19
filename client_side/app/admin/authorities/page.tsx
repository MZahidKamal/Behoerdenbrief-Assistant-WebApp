/**
 * Admin page `/admin/authorities` (SCREENS S-17). For now only the title;
 * the authority list and its forms come with T-119.
 */
import { useTranslations } from "next-intl";

// The guards in app/admin/layout.tsx show this page only after the browser
// knows the account and the admin access, so a navigation here cannot be
// instant (MEMORY D-237, D-293).
export const instant = false;

/**
 * The authorities page of the admin area.
 *
 * @returns The page content.
 */
export default function AdminAuthoritiesPage() {
  const translateAdminAuthorities = useTranslations("adminAuthorities");
  return (
    <h1 className="text-h1 text-foreground">
      {translateAdminAuthorities("title")}
    </h1>
  );
}
