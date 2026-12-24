"use client";

/**
 * The options of a field to choose an authority (SCREENS S-18), used by the
 * filter and by the form for a new source.
 */
import { useTranslations } from "next-intl";

import type { AdminAuthority } from "@/features/admin/authority-types";

/**
 * One option for each authority. An inactive one says so in words; its
 * sources can still be read and changed.
 *
 * @param props - The component props.
 * @param props.authorities - The authorities in the order of the server.
 * @returns The options.
 */
export function AuthorityOptions({
  authorities,
}: {
  authorities: readonly AdminAuthority[];
}) {
  const translateSources = useTranslations("adminKnowledgeSources");
  return authorities.map((authority) => (
    <option key={authority.id} value={authority.id}>
      {authority.is_active
        ? authority.display_name
        : translateSources("authorityInactive", {
            name: authority.display_name,
          })}
    </option>
  ));
}
