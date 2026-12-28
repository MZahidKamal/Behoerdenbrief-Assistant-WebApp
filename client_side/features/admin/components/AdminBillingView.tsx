"use client";

/**
 * The content of the admin billing page (SCREENS S-22; PRD AD-09): the
 * invoices of all users with a filter for the status and the period. The page
 * shows only the type of a payment method, never more.
 */
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/Badge";
import { Card, CardContent } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import {
  getInvoiceStatusDisplay,
  invoiceStatusMessageKeys,
} from "@/features/admin/admin-list-labels";
import {
  invoiceStatuses,
  type AdminInvoice,
} from "@/features/admin/admin-list-types";
import { AdminFilterForm } from "@/features/admin/components/AdminFilterForm";
import {
  AdminListDetail,
  MissingValue,
} from "@/features/admin/components/AdminListDetail";
import { AdminListFrame } from "@/features/admin/components/AdminListFrame";
import { OpenPageContent } from "@/features/admin/components/OpenPageContent";
import { useAdminInvoiceList } from "@/features/admin/hooks/useAdminInvoiceList";
import {
  formatPriceAmount,
  getPaymentMethodTextKey,
} from "@/features/billing/subscription-display";
import { formatTimeStampAsGermanDate } from "@/lib/german-date";

const statusFilterId = "admin-invoice-filter-status";

/** One invoice; a draft has no number and no date yet. */
function InvoiceCard({ invoice }: { invoice: AdminInvoice }) {
  const translateBilling = useTranslations("adminBilling");
  const translateSubscription = useTranslations("subscription");
  const status = getInvoiceStatusDisplay(invoice.invoice_status);
  const paymentMethodKey = getPaymentMethodTextKey(invoice.payment_method_type);

  return (
    <Card>
      <CardContent className="flex min-w-0 flex-col gap-4">
        <h2 className="text-h3 wrap-anywhere text-foreground">
          {invoice.invoice_number ?? translateBilling(status.textKey)}
        </h2>
        <dl className="grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2">
          <AdminListDetail label={translateBilling("customerNumberLabel")}>
            {invoice.customer_number}
          </AdminListDetail>
          <AdminListDetail label={translateBilling("amountLabel")}>
            {formatPriceAmount(invoice.amount_cents, invoice.currency)}
          </AdminListDetail>
          <AdminListDetail label={translateBilling("statusLabel")}>
            <Badge variant={status.badgeVariant}>
              {translateBilling(status.textKey)}
            </Badge>
          </AdminListDetail>
          <AdminListDetail label={translateSubscription("paymentMethodLabel")}>
            {paymentMethodKey === null ? (
              <MissingValue />
            ) : (
              translateSubscription(paymentMethodKey)
            )}
          </AdminListDetail>
          <AdminListDetail label={translateBilling("issuedLabel")}>
            {invoice.issued_at === null ? (
              <MissingValue />
            ) : (
              formatTimeStampAsGermanDate(invoice.issued_at)
            )}
          </AdminListDetail>
          <AdminListDetail label={translateBilling("paidLabel")}>
            {invoice.paid_at === null ? (
              <MissingValue />
            ) : (
              formatTimeStampAsGermanDate(invoice.paid_at)
            )}
          </AdminListDetail>
        </dl>
      </CardContent>
    </Card>
  );
}

/** The filters and the list. */
function AdminBillingContent() {
  const translateBilling = useTranslations("adminBilling");
  const translateLists = useTranslations("adminLists");
  const {
    list,
    isFiltered,
    invoiceStatus,
    chooseInvoiceStatus,
    applyFilters,
    clearFilters,
  } = useAdminInvoiceList();

  return (
    <AdminListFrame
      title={translateBilling("title")}
      introText={translateBilling("introText")}
      emptyText={translateBilling(isFiltered ? "emptyFilterText" : "emptyText")}
      list={list}
      renderCards={(invoicePage, isBusy) => (
        <ul
          aria-label={translateBilling("listLabel")}
          aria-busy={isBusy || undefined}
          className="flex flex-col gap-4"
        >
          {/* The answer has no id of an invoice, and a draft no number. */}
          {invoicePage.items.map((invoice, index) => (
            <li key={`${invoicePage.page}-${index}`}>
              <InvoiceCard invoice={invoice} />
            </li>
          ))}
        </ul>
      )}
    >
      <AdminFilterForm onApply={applyFilters} onClear={clearFilters}>
        <Field className="md:col-span-2">
          <Label htmlFor={statusFilterId}>
            {translateBilling("statusLabel")}
          </Label>
          <NativeSelect
            id={statusFilterId}
            value={invoiceStatus ?? ""}
            onChange={(event) => {
              chooseInvoiceStatus(
                invoiceStatuses.find(
                  (status) => status === event.target.value,
                ) ?? null,
              );
            }}
          >
            <option value="">{translateLists("filterAll")}</option>
            {invoiceStatuses.map((status) => (
              <option key={status} value={status}>
                {translateBilling(invoiceStatusMessageKeys[status])}
              </option>
            ))}
          </NativeSelect>
        </Field>
      </AdminFilterForm>
    </AdminListFrame>
  );
}

/**
 * The billing page. It shows only after AdminRouteGuard let the admin in.
 *
 * @returns The page content; nothing stays when the admin leaves the page.
 */
export function AdminBillingView() {
  return (
    <OpenPageContent>
      <AdminBillingContent />
    </OpenPageContent>
  );
}
