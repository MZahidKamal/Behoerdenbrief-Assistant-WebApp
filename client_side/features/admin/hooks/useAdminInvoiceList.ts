/**
 * Hook of the admin billing page (SCREENS S-22; PRD AD-09): the list of
 * `GET /api/v1/admin/invoices` and its filters (API_DESIGN §5.7).
 */
import { useState } from "react";

import type { InvoiceStatus } from "@/features/admin/admin-list-types";
import { useAdminList } from "@/features/admin/hooks/useAdminList";
import { noPeriod, type ListPeriod } from "@/features/admin/list-period";
import { requestApi } from "@/lib/api";

/** What the invoice list shows; null shows all. */
type AdminInvoiceFilters = ListPeriod & {
  invoiceStatus: InvoiceStatus | null;
};

const allInvoices: AdminInvoiceFilters = { ...noPeriod, invoiceStatus: null };

/**
 * Give the invoice list with its filters.
 *
 * @returns `list` (see useAdminList), `isFiltered`, the chosen
 *   `invoiceStatus` of the form with `chooseInvoiceStatus`, and the functions
 *   `applyFilters` (with the checked period) and `clearFilters`. A choice
 *   works only after `applyFilters`.
 */
export function useAdminInvoiceList() {
  const list = useAdminList({
    listName: "invoices",
    initialFilters: allInvoices,
    requestPage: ({ filters, page, accessToken, signal }) =>
      requestApi("/api/v1/admin/invoices", {
        method: "GET",
        accessToken,
        queryParameters: {
          invoice_status: filters.invoiceStatus ?? undefined,
          from: filters.from ?? undefined,
          to: filters.to ?? undefined,
          page,
        },
        signal,
      }),
  });
  const [invoiceStatus, chooseInvoiceStatus] = useState<InvoiceStatus | null>(
    null,
  );

  return {
    list,
    isFiltered: Object.values(list.filters).some((value) => value !== null),
    invoiceStatus,
    chooseInvoiceStatus,
    applyFilters: (period: ListPeriod) => {
      list.changeFilters({ ...period, invoiceStatus });
    },
    clearFilters: () => {
      chooseInvoiceStatus(null);
      list.changeFilters(allInvoices);
    },
  };
}
