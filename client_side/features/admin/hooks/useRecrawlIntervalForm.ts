/**
 * Hook with the logic of the settings card (SCREENS S-18; PRD AD-03): the
 * typed number, its check, the one request and the status text.
 *
 * The field shows the saved number until the admin types. From then on it
 * shows only the typed text, so a reload in the background never changes it.
 */
import { useEffect, useRef, useState } from "react";

import { useChangeRecrawlInterval } from "@/features/admin/hooks/useApplicationSettings";
import { recrawlIntervalSchema } from "@/features/admin/recrawl-interval-schema";
import { useFormCloseStatus } from "@/lib/useFormCloseStatus";

/** How the last save ended; `unchanged` sent no request. */
export type RecrawlIntervalSaveResult = "saved" | "unchanged";

/**
 * Give the state of the form.
 *
 * @param savedIntervalDays - The number of days that the server has.
 * @returns `intervalText` (what the field shows), `hasFieldError`,
 *   `isErrorSummaryShown` with its `errorSummaryRef`, `isSaving`,
 *   `saveError`, `saveResult`, and the functions `changeIntervalText`,
 *   `checkField` (after the field lost the focus) and `saveInterval`.
 */
export function useRecrawlIntervalForm(savedIntervalDays: number) {
  const changeInterval = useChangeRecrawlInterval();
  const {
    closeResult: saveResult,
    showCloseResult: showSaveResult,
    clearCloseResult: clearSaveResult,
  } = useFormCloseStatus<RecrawlIntervalSaveResult>();

  // Null while the admin has typed nothing.
  const [typedText, setTypedText] = useState<string | null>(null);
  const [isFieldChecked, setIsFieldChecked] = useState(false);
  const [isSubmitRefused, setIsSubmitRefused] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState<unknown>(null);
  // A state changes only with the next render, so the guard is a ref.
  const isSavingRef = useRef(false);

  const errorSummaryRef = useRef<HTMLDivElement>(null);
  const [refusedSubmitCount, setRefusedSubmitCount] = useState(0);
  // The refused submit whose summary already took the focus.
  const focusedRefusedSubmitCountRef = useRef(0);

  const intervalText = typedText ?? String(savedIntervalDays);
  const checkedInterval = recrawlIntervalSchema.safeParse(intervalText);
  const hasFieldError = isFieldChecked && !checkedInterval.success;

  // After each refused submit, the focus goes to the error summary, once.
  useEffect(() => {
    if (
      refusedSubmitCount === focusedRefusedSubmitCountRef.current ||
      errorSummaryRef.current === null
    ) {
      return;
    }
    focusedRefusedSubmitCountRef.current = refusedSubmitCount;
    errorSummaryRef.current.focus();
  });

  /** Keep what the admin types. */
  function changeIntervalText(newText: string) {
    setTypedText(newText);
  }

  /** Check a typed text when the field loses the focus. */
  function checkField() {
    if (typedText !== null) {
      setIsFieldChecked(true);
    }
  }

  /** Check the number and send it, when it is another one. */
  async function saveInterval(): Promise<void> {
    if (isSavingRef.current) {
      return;
    }
    clearSaveResult();
    setSaveError(null);
    if (!checkedInterval.success) {
      setIsFieldChecked(true);
      setIsSubmitRefused(true);
      setRefusedSubmitCount((previousCount) => previousCount + 1);
      return;
    }
    setIsFieldChecked(false);
    setIsSubmitRefused(false);

    /** Show the result; a text that was typed meanwhile stays. */
    function finishSave(result: RecrawlIntervalSaveResult) {
      setTypedText((currentText) =>
        currentText === typedText ? null : currentText,
      );
      showSaveResult(result, () => null);
    }

    if (checkedInterval.data === savedIntervalDays) {
      finishSave("unchanged");
      return;
    }
    isSavingRef.current = true;
    setIsSaving(true);
    try {
      await changeInterval.mutateAsync(checkedInterval.data);
      finishSave("saved");
    } catch (error) {
      setSaveError(error);
    } finally {
      isSavingRef.current = false;
      setIsSaving(false);
    }
  }

  return {
    intervalText,
    hasFieldError,
    isErrorSummaryShown: hasFieldError && isSubmitRefused,
    errorSummaryRef,
    isSaving,
    saveError,
    saveResult,
    changeIntervalText,
    checkField,
    saveInterval,
  };
}
