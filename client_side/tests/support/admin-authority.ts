/**
 * Shared test builder for an authority in the admin view (API_DESIGN §5.2).
 */
import type { AdminAuthority } from "@/features/admin/authority-types";

/**
 * Build an authority as `GET /api/v1/admin/authorities` gives it.
 *
 * @param changedFields - Fields that differ from the default authority.
 * @returns The authority: active, with one other name and no sources.
 */
export function buildAdminAuthority(
  changedFields: Partial<AdminAuthority> = {},
): AdminAuthority {
  return {
    id: "9a1b0000-0000-4000-8000-000000000001",
    display_name: "Techniker Krankenkasse (TK)",
    description: "Gesetzliche Krankenkasse",
    alternative_names: ["Die Techniker"],
    is_active: true,
    knowledge_source_count: 0,
    indexed_knowledge_source_count: 0,
    created_at: "2026-12-01T09:15:00Z",
    updated_at: "2026-12-18T22:30:00Z",
    ...changedFields,
  };
}
