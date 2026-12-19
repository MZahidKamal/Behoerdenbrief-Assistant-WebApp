/**
 * `/admin` itself has no content: it opens the authorities page (SCREENS
 * S-16).
 */
import { redirect } from "next/navigation";

import { adminAuthoritiesPath } from "@/features/admin/admin-paths";

/**
 * Send `/admin` to the first admin page.
 *
 * @returns Never; `redirect` ends the render.
 */
export default function AdminPage(): never {
  redirect(adminAuthoritiesPath);
}
