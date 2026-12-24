"use client";

/**
 * The two filters of the admin source list (SCREENS S-18; PRD AD-04): the
 * authority and the status. A choice works at once, without a button.
 */
import { useTranslations } from "next-intl";

import { Field } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import type { AdminAuthority } from "@/features/admin/authority-types";
import { AuthorityOptions } from "@/features/admin/components/AuthorityOptions";
import type { KnowledgeSourceFilters } from "@/features/admin/hooks/useKnowledgeSourceList";
import { statusMessageKeys } from "@/features/admin/knowledge-source-labels";
import { indexingStatuses } from "@/features/admin/knowledge-source-types";

const authorityFilterId = "knowledge-source-filter-authority";
const statusFilterId = "knowledge-source-filter-status";

/** The props of the filters. */
type KnowledgeSourceFilterFieldsProps = {
  /** All authorities, also the inactive ones. */
  authorities: readonly AdminAuthority[];
  /** The filters that are set now. */
  filters: KnowledgeSourceFilters;
  /** Called with the changed filter. */
  onChange: (changedFilters: Partial<KnowledgeSourceFilters>) => void;
};

/**
 * The filter fields, side by side from 768px.
 *
 * @param props - See {@link KnowledgeSourceFilterFieldsProps}.
 * @returns The group with both fields.
 */
export function KnowledgeSourceFilterFields({
  authorities,
  filters,
  onChange,
}: KnowledgeSourceFilterFieldsProps) {
  const translateSources = useTranslations("adminKnowledgeSources");

  return (
    <div
      role="group"
      aria-label={translateSources("filtersLabel")}
      className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-2"
    >
      <Field>
        <Label htmlFor={authorityFilterId}>
          {translateSources("authorityLabel")}
        </Label>
        <NativeSelect
          id={authorityFilterId}
          value={filters.authorityId ?? ""}
          onChange={(event) => {
            onChange({ authorityId: event.target.value || null });
          }}
        >
          <option value="">{translateSources("filterAll")}</option>
          <AuthorityOptions authorities={authorities} />
        </NativeSelect>
      </Field>
      <Field>
        <Label htmlFor={statusFilterId}>
          {translateSources("statusLabel")}
        </Label>
        <NativeSelect
          id={statusFilterId}
          value={filters.indexingStatus ?? ""}
          onChange={(event) => {
            onChange({
              indexingStatus:
                indexingStatuses.find(
                  (status) => status === event.target.value,
                ) ?? null,
            });
          }}
        >
          <option value="">{translateSources("filterAll")}</option>
          {indexingStatuses.map((status) => (
            <option key={status} value={status}>
              {translateSources(statusMessageKeys[status])}
            </option>
          ))}
        </NativeSelect>
      </Field>
    </div>
  );
}
