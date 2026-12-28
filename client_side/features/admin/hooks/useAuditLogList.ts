/**
 * Hook of the audit log page (SCREENS S-24; PRD AD-13): the list of
 * `GET /api/v1/admin/audit-logs` and its filters (API_DESIGN §5.8).
 */
import { useState } from "react";

import type {
  AuditActionType,
  AuditLogEntry,
} from "@/features/admin/admin-list-types";
import { useAdminList } from "@/features/admin/hooks/useAdminList";
import { noPeriod, type ListPeriod } from "@/features/admin/list-period";
import { requestApi } from "@/lib/api";

/** The admin whose entries show: the id for the API, the number for the page. */
type FilteredAdmin = { userId: string; customerNumber: string };

/** The two choices of the filter form; null shows all. */
type AuditLogChoices = {
  actionType: AuditActionType | null;
  targetTable: string | null;
};

type AuditLogFilters = ListPeriod &
  AuditLogChoices & { admin: FilteredAdmin | null };

const noChoices: AuditLogChoices = { actionType: null, targetTable: null };
const allEntries: AuditLogFilters = { ...noPeriod, ...noChoices, admin: null };

/**
 * Give the audit log with its filters.
 *
 * @returns `list` (see useAdminList), `isFiltered`, the `choices` of the
 *   form with `changeChoices`, and the functions `applyFilters` (with the
 *   checked period), `clearFilters`, `showOnlyAdminOf` (an entry) and
 *   `showAllAdmins`. The last two work at once and keep the other filters.
 */
export function useAuditLogList() {
  const list = useAdminList({
    listName: "audit-logs",
    initialFilters: allEntries,
    requestPage: ({ filters, page, accessToken, signal }) =>
      requestApi("/api/v1/admin/audit-logs", {
        method: "GET",
        accessToken,
        queryParameters: {
          admin_user_id: filters.admin?.userId,
          target_table: filters.targetTable ?? undefined,
          action_type: filters.actionType ?? undefined,
          from: filters.from ?? undefined,
          to: filters.to ?? undefined,
          page,
        },
        signal,
      }),
  });
  const [choices, setChoices] = useState(noChoices);

  return {
    list,
    isFiltered: Object.values(list.filters).some((value) => value !== null),
    choices,
    changeChoices: (changedChoices: Partial<AuditLogChoices>) => {
      setChoices((currentChoices) => ({ ...currentChoices, ...changedChoices }));
    },
    applyFilters: (period: ListPeriod) => {
      list.changeFilters({ ...list.filters, ...choices, ...period });
    },
    clearFilters: () => {
      setChoices(noChoices);
      list.changeFilters(allEntries);
    },
    showOnlyAdminOf: (entry: AuditLogEntry) => {
      list.changeFilters({
        ...list.filters,
        admin: {
          userId: entry.admin_user_id,
          customerNumber: entry.admin_customer_number,
        },
      });
    },
    showAllAdmins: () => {
      list.changeFilters({ ...list.filters, admin: null });
    },
  };
}
