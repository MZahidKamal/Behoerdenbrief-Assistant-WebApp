"use client";

/**
 * The filter form of an admin list with a period (SCREENS S-22, S-24): the
 * own fields of the page, the first and the last day, and one button for all
 * of them. A second button clears them. Nothing is sent before a button is
 * pressed, because a half typed day is no day (MEMORY D-353).
 */
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { usePeriodForm } from "@/features/admin/hooks/usePeriodForm";
import type {
  ListPeriod,
  PeriodFieldError,
  PeriodFieldName,
} from "@/features/admin/list-period";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";

// The two period fields in their order, with their message keys.
const periodFields = [
  { fieldName: "from", labelKey: "periodFromLabel" },
  { fieldName: "to", labelKey: "periodToLabel" },
] as const;

// The message key of each period error.
const periodErrorKeys = {
  invalidFormat: "periodFormatText",
  invalidDate: "periodDateText",
  outOfRange: "periodRangeText",
  beforeFirstDay: "periodOrderText",
} as const satisfies Record<PeriodFieldError, string>;

/** Give the id of a period field. */
function getPeriodFieldId(fieldName: PeriodFieldName): string {
  return `admin-filter-${fieldName}`;
}

/** The props of {@link AdminFilterForm}. */
type AdminFilterFormProps = {
  /** The own filter fields of the page, before the period. */
  children: ReactNode;
  /** Called with the checked period; the page adds its own filters. */
  onApply: (period: ListPeriod) => void;
  /** Called after the period fields were emptied. */
  onClear: () => void;
};

/**
 * Show the filter form.
 *
 * @param props - See {@link AdminFilterFormProps}.
 * @returns The form.
 */
export function AdminFilterForm({
  children,
  onApply,
  onClear,
}: AdminFilterFormProps) {
  const translateLists = useTranslations("adminLists");
  const { errorSummaryRef, ...periodForm } = usePeriodForm();

  /** Give the error text of a period field, or undefined without one. */
  function getErrorText(fieldName: PeriodFieldName): string | undefined {
    const fieldError = periodForm.fieldErrors[fieldName];
    return fieldError === undefined
      ? undefined
      : translateLists(periodErrorKeys[fieldError]);
  }

  return (
    // The fields have no name, so the browser itself never sends them.
    <form
      noValidate
      method="post"
      aria-label={translateLists("filtersLabel")}
      onSubmit={(event) => {
        event.preventDefault();
        const period = periodForm.submitPeriod();
        if (period !== null) {
          onApply(period);
        }
      }}
      className="flex min-w-0 flex-col gap-4"
    >
      {periodForm.isErrorSummaryShown && (
        <ErrorSummary
          ref={errorSummaryRef}
          title={translateLists("errorSummaryTitle")}
          items={periodFields.flatMap(({ fieldName, labelKey }) => {
            const errorText = getErrorText(fieldName);
            return errorText === undefined
              ? []
              : [
                  {
                    targetId: getPeriodFieldId(fieldName),
                    text: translateLists("errorSummaryItem", {
                      fieldLabel: translateLists(labelKey),
                      errorText,
                    }),
                  },
                ];
          })}
        />
      )}

      <div className="grid min-w-0 grid-cols-1 items-start gap-4 md:grid-cols-2">
        {children}
        {periodFields.map(({ fieldName, labelKey }) => {
          const fieldId = getPeriodFieldId(fieldName);
          const errorText = getErrorText(fieldName);
          return (
            <Field key={fieldName}>
              <Label htmlFor={fieldId}>{translateLists(labelKey)}</Label>
              {/* A text field: a date field gives an empty text for a half
                  typed day, so the page could not tell the admin. */}
              <Input
                id={fieldId}
                type="text"
                autoComplete="off"
                value={periodForm.texts[fieldName]}
                aria-invalid={errorText !== undefined || undefined}
                aria-describedby={joinDescriptionIds([
                  errorText !== undefined && `${fieldId}-error`,
                  `${fieldId}-hint`,
                ])}
                onChange={(event) => {
                  periodForm.changeText(fieldName, event.target.value);
                }}
                onBlur={() => {
                  periodForm.checkField(fieldName);
                }}
              />
              <FieldMessages
                errorId={`${fieldId}-error`}
                errorText={errorText}
                hintId={`${fieldId}-hint`}
                hintText={translateLists("periodHint")}
              />
            </Field>
          );
        })}
      </div>

      <div className="flex flex-col gap-3 md:flex-row md:flex-wrap">
        <Button
          type="submit"
          variant="outline"
          onMouseDown={keepFieldFocusOnMouseDown}
        >
          {translateLists("applyFiltersButton")}
        </Button>
        <Button
          type="button"
          variant="outline"
          onMouseDown={keepFieldFocusOnMouseDown}
          onClick={() => {
            periodForm.clearPeriod();
            onClear();
          }}
        >
          {translateLists("clearFiltersButton")}
        </Button>
      </div>
    </form>
  );
}
