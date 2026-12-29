import { useEffect, useRef, useState } from "react";

/**
 * Move the focus to the error summary after each refused submit, once
 * (UI_DESIGN §11).
 *
 * @returns `errorSummaryRef` for the summary, and `focusErrorSummary`. The
 *   summary can appear one render after the call.
 */
export function useErrorSummaryFocus() {
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  const [refusedSubmitCount, setRefusedSubmitCount] = useState(0);
  // The refused submit whose summary already took the focus.
  const focusedSubmitCountRef = useRef(0);

  useEffect(() => {
    if (
      refusedSubmitCount === focusedSubmitCountRef.current ||
      errorSummaryRef.current === null
    ) {
      return;
    }
    focusedSubmitCountRef.current = refusedSubmitCount;
    errorSummaryRef.current.focus();
  });

  return {
    errorSummaryRef,
    focusErrorSummary: () => {
      setRefusedSubmitCount((previousCount) => previousCount + 1);
    },
  };
}
