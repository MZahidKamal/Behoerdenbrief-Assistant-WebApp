/**
 * The generated API types of the admin authorities endpoints (SCREENS S-17;
 * API_DESIGN §5.2), under short names for the authorities page.
 */
import type { components } from "@/lib/api/schema";

/** One authority in the admin view (`AdminAuthorityResponse`). */
export type AdminAuthority = components["schemas"]["AdminAuthorityResponse"];

/** The body of `POST /api/v1/admin/authorities`. */
export type AuthorityCreateRequest =
  components["schemas"]["AuthorityCreateRequest"];

/** The body of `PATCH /api/v1/admin/authorities/{authority_id}`. */
export type AuthorityChangeRequest =
  components["schemas"]["AuthorityChangeRequest"];
