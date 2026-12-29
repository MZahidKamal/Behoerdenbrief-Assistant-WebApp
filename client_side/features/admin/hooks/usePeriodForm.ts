/**
 * Hook with the state of the two period fields of an admin list (SCREENS
 * S-22, S-24): the typed days, their errors, and the period to send. The days
 * work only with the button of the form, because a half typed day is no day.
 */
import { useState } from "react";

import {
  readListPeriod,
  type ListPeriod,
  type PeriodFieldName,
  type PeriodTexts,
} from "@/features/admin/list-period";
import { useErrorSummaryFocus } from "@/features/admin/hooks/useErrorSummaryFocus";

const emptyTexts: PeriodTexts = { from: "", to: "" };
const noCheckedFields = { from: false, to: false };

/** The state and the functions of {@link usePeriodForm}. */
export type PeriodForm = ReturnType<typeof usePeriodForm>;

/**
 * Give the state of the period fields.
 *
 * @returns `texts`, `fieldErrors`, `isErrorSummaryShown` with its
 *   `errorSummaryRef`, and the functions `changeText`, `checkField` (after a
 *   field lost the focus), `submitPeriod` (the period, or null after an
 *   error) and `clearPeriod`.
 */
export function usePeriodForm() {
  const [texts, setTexts] = useState(emptyTexts);
  const [checkedFields, setCheckedFields] = useState(noCheckedFields);
  const [isSubmitRefused, setIsSubmitRefused] = useState(false);
  const { errorSummaryRef, focusErrorSummary } = useErrorSummaryFocus();

  const { period, errors } = readListPeriod(texts);
  const fieldErrors = {
    from: checkedFields.from ? errors.from : undefined,
    to: checkedFields.to ? errors.to : undefined,
  };
  const hasFieldError =
    fieldErrors.from !== undefined || fieldErrors.to !== undefined;

  /** Check both days; null means that nothing may be sent. */
  function submitPeriod(): ListPeriod | null {
    if (period === null) {
      setCheckedFields({ from: true, to: true });
      setIsSubmitRefused(true);
      focusErrorSummary();
      return null;
    }
    setCheckedFields(noCheckedFields);
    setIsSubmitRefused(false);
    return period;
  }

  /** Empty both fields and take their errors away. */
  function clearPeriod() {
    setTexts(emptyTexts);
    setCheckedFields(noCheckedFields);
    setIsSubmitRefused(false);
  }

  return {
    texts,
    fieldErrors,
    isErrorSummaryShown: hasFieldError && isSubmitRefused,
    errorSummaryRef,
    changeText: (fieldName: PeriodFieldName, text: string) => {
      setTexts((currentTexts) => ({ ...currentTexts, [fieldName]: text }));
    },
    checkField: (fieldName: PeriodFieldName) => {
      setCheckedFields((currentFields) => ({
        ...currentFields,
        [fieldName]: true,
      }));
    },
    submitPeriod,
    clearPeriod,
  };
}
