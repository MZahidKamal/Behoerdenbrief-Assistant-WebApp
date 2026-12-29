"use client";

/**
 * The content of the audit log page (SCREENS S-24; PRD AD-13): what the
 * admins did, with filters. It is read only: there is no button to change or
 * delete an entry.
 */
import { useTranslations } from "next-intl";
import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import {
  auditActionMessageKeys,
  auditTableMessageKeys,
  getAuditTableMessageKey,
} from "@/features/admin/admin-list-labels";
import {
  auditActionTypes,
  auditedTables,
  type AuditLogEntry,
} from "@/features/admin/admin-list-types";
import {
  readAuditFieldChanges,
  type AuditFieldChange,
  type AuditValueDisplay,
} from "@/features/admin/audit-log-value";
import { AdminFilterForm } from "@/features/admin/components/AdminFilterForm";
import {
  AdminListDetail,
  MissingValue,
} from "@/features/admin/components/AdminListDetail";
import {
  AdminListFrame,
  focusAdminListTitle,
} from "@/features/admin/components/AdminListFrame";
import { OpenPageContent } from "@/features/admin/components/OpenPageContent";
import { useAuditLogList } from "@/features/admin/hooks/useAuditLogList";
import { formatTimeStampAsGermanDateAndTime } from "@/lib/german-date";

const actionFilterId = "audit-log-filter-action";
const tableFilterId = "audit-log-filter-table";

/** One old or new value, always as plain text and never as HTML. */
function AuditValue({ value }: { value: AuditValueDisplay }) {
  const translateAuditLog = useTranslations("adminAuditLog");
  switch (value.kind) {
    case "none":
      return <MissingValue />;
    case "yes":
      return translateAuditLog("valueYes");
    case "no":
      return translateAuditLog("valueNo");
    case "emptyText":
      return translateAuditLog("valueEmptyText");
    case "emptyList":
      return translateAuditLog("valueEmptyList");
    case "text":
      return <span className="whitespace-pre-wrap">{value.text}</span>;
    case "list":
      return (
        <ul className="list-disc pl-5">
          {value.items.map((item, index) => (
            <li key={index}>
              <AuditValue value={item} />
            </li>
          ))}
        </ul>
      );
  }
}

/** The changed fields of one entry, each with its old and its new value. */
function AuditFieldChanges({
  fieldChanges,
}: {
  fieldChanges: readonly AuditFieldChange[];
}) {
  const translateAuditLog = useTranslations("adminAuditLog");
  return (
    <ul className="flex min-w-0 flex-col gap-4">
      {fieldChanges.map(({ fieldName, oldValue, newValue }) => (
        <li key={fieldName} className="min-w-0">
          <h3 className="text-body font-medium wrap-anywhere text-foreground">
            {fieldName}
          </h3>
          <dl className="grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2">
            <AdminListDetail label={translateAuditLog("oldValueLabel")}>
              <AuditValue value={oldValue} />
            </AdminListDetail>
            <AdminListDetail label={translateAuditLog("newValueLabel")}>
              <AuditValue value={newValue} />
            </AdminListDetail>
          </dl>
        </li>
      ))}
    </ul>
  );
}

/** The props of one entry card. */
type AuditLogCardProps = {
  entry: AuditLogEntry;
  /** True when the list already shows only the admin of this entry. */
  isAdminFiltered: boolean;
  onShowOnlyAdmin: () => void;
};

/** One entry; its table and its action are the title. */
function AuditLogCard({
  entry,
  isAdminFiltered,
  onShowOnlyAdmin,
}: AuditLogCardProps) {
  const translateAuditLog = useTranslations("adminAuditLog");
  const [areDetailsOpen, setAreDetailsOpen] = useState(false);
  const detailsId = useId();
  const fieldChanges = readAuditFieldChanges(entry.change_details);

  // The server can be newer than this page: a new action or table shows its
  // raw name.
  const tableKey = getAuditTableMessageKey(entry.target_table);
  const tableText =
    tableKey === null ? entry.target_table : translateAuditLog(tableKey);
  const actionText = Object.hasOwn(auditActionMessageKeys, entry.action_type)
    ? translateAuditLog(auditActionMessageKeys[entry.action_type])
    : entry.action_type;

  return (
    <Card>
      <CardContent className="flex min-w-0 flex-col gap-4">
        <h2 className="text-h3 wrap-anywhere text-foreground">
          {translateAuditLog("entryTitle", {
            table: tableText,
            action: actionText,
          })}
        </h2>
        <dl className="grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2">
          <AdminListDetail label={translateAuditLog("timeLabel")}>
            {formatTimeStampAsGermanDateAndTime(entry.created_at)}
          </AdminListDetail>
          <AdminListDetail label={translateAuditLog("adminLabel")}>
            {entry.admin_customer_number}
          </AdminListDetail>
          <AdminListDetail label={translateAuditLog("targetLabel")} isWide>
            {entry.target_id ?? <MissingValue />}
          </AdminListDetail>
        </dl>

        <div className="flex flex-col gap-3 md:flex-row md:flex-wrap">
          {fieldChanges.length > 0 && (
            <Button
              type="button"
              variant="outline"
              aria-expanded={areDetailsOpen}
              aria-controls={detailsId}
              onClick={() => {
                setAreDetailsOpen((wereOpen) => !wereOpen);
              }}
            >
              {translateAuditLog("detailsButton")}
            </Button>
          )}
          {/* It blocks when it has nothing to do, and so keeps the focus. */}
          <Button
            type="button"
            variant="outline"
            disabled={isAdminFiltered}
            focusableWhenDisabled
            aria-label={translateAuditLog("onlyAdminButtonLabel", {
              customerNumber: entry.admin_customer_number,
            })}
            onClick={onShowOnlyAdmin}
          >
            {translateAuditLog("onlyAdminButton")}
          </Button>
        </div>

        <div id={detailsId} hidden={!areDetailsOpen}>
          {areDetailsOpen && <AuditFieldChanges fieldChanges={fieldChanges} />}
        </div>
      </CardContent>
    </Card>
  );
}

/** The filters and the list. */
function AdminAuditLogContent() {
  const translateAuditLog = useTranslations("adminAuditLog");
  const translateLists = useTranslations("adminLists");
  const {
    list,
    isFiltered,
    choices,
    changeChoices,
    applyFilters,
    clearFilters,
    showOnlyAdminOf,
    showAllAdmins,
  } = useAuditLogList();
  const filteredAdmin = list.filters.admin;

  return (
    <AdminListFrame
      title={translateAuditLog("title")}
      introText={translateAuditLog("introText")}
      emptyText={translateAuditLog(isFiltered ? "emptyFilterText" : "emptyText")}
      list={list}
      renderCards={(entryPage, isBusy) => (
        <ul
          aria-label={translateAuditLog("listLabel")}
          aria-busy={isBusy || undefined}
          className="flex flex-col gap-4"
        >
          {entryPage.items.map((entry) => (
            <li key={entry.id}>
              <AuditLogCard
                entry={entry}
                isAdminFiltered={filteredAdmin?.userId === entry.admin_user_id}
                onShowOnlyAdmin={() => {
                  showOnlyAdminOf(entry);
                }}
              />
            </li>
          ))}
        </ul>
      )}
    >
      <AdminFilterForm onApply={applyFilters} onClear={clearFilters}>
        <Field>
          <Label htmlFor={actionFilterId}>
            {translateAuditLog("actionLabel")}
          </Label>
          <NativeSelect
            id={actionFilterId}
            value={choices.actionType ?? ""}
            onChange={(event) => {
              changeChoices({
                actionType:
                  auditActionTypes.find(
                    (actionType) => actionType === event.target.value,
                  ) ?? null,
              });
            }}
          >
            <option value="">{translateLists("filterAll")}</option>
            {auditActionTypes.map((actionType) => (
              <option key={actionType} value={actionType}>
                {translateAuditLog(auditActionMessageKeys[actionType])}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field>
          <Label htmlFor={tableFilterId}>
            {translateAuditLog("tableLabel")}
          </Label>
          <NativeSelect
            id={tableFilterId}
            value={choices.targetTable ?? ""}
            onChange={(event) => {
              changeChoices({ targetTable: event.target.value || null });
            }}
          >
            <option value="">{translateLists("filterAll")}</option>
            {auditedTables.map((table) => (
              <option key={table} value={table}>
                {translateAuditLog(auditTableMessageKeys[table])}
              </option>
            ))}
          </NativeSelect>
        </Field>
      </AdminFilterForm>

      {filteredAdmin !== null && (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-body text-foreground">
            {translateAuditLog("onlyAdminText", {
              customerNumber: filteredAdmin.customerNumber,
            })}
          </p>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              // This button leaves the page with the filter.
              focusAdminListTitle();
              showAllAdmins();
            }}
          >
            {translateAuditLog("allAdminsButton")}
          </Button>
        </div>
      )}
    </AdminListFrame>
  );
}

/**
 * The audit log page. It shows only after AdminRouteGuard let the admin in.
 *
 * @returns The page content; nothing stays when the admin leaves the page.
 */
export function AdminAuditLogView() {
  return (
    <OpenPageContent>
      <AdminAuditLogContent />
    </OpenPageContent>
  );
}
