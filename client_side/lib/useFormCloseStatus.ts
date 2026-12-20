/**
 * Hook for the end of an edit on the profile page and the admin
 * authorities page (SCREENS S-13, S-17; MEMORY D-240): it keeps how the
 * last form closed for a status text, clears
 * that text after a while, and moves the focus to a chosen element once
 * per close.
 */
import { useEffect, useRef, useState } from "react";

// How long the status text stays after a form closed (MEMORY D-240).
const statusTextDisplayMilliseconds = 5000;

/** Gives the element that takes the focus after a close, or null. */
type FocusTargetGetter = () => HTMLElement | null;

/**
 * Give the close status of the forms of one card.
 *
 * The state changes only in event handlers, never during render, so a
 * page that Next.js hid and shows again learns nothing old (MEMORY D-237).
 *
 * @returns `closeResult` (how the last form closed, or null), and the
 *   functions `showCloseResult` and `clearCloseResult`.
 */
export function useFormCloseStatus<CloseResult extends string>() {
  const [closeResult, setCloseResult] = useState<CloseResult | null>(null);
  const [closedFormCount, setClosedFormCount] = useState(0);
  // The close whose focus target already took the focus.
  const focusedClosedFormCountRef = useRef(0);
  // Gives the element of the last close; set in event handlers only, and
  // null until the first close.
  const getFocusTargetRef = useRef<FocusTargetGetter | null>(null);

  // After each close, the focus goes to the chosen element once it is on
  // the page again, and only once per close.
  useEffect(() => {
    const focusTargetElement = getFocusTargetRef.current?.() ?? null;
    if (
      closedFormCount === focusedClosedFormCountRef.current ||
      focusTargetElement === null
    ) {
      return;
    }
    focusedClosedFormCountRef.current = closedFormCount;
    focusTargetElement.focus();
  });

  // The status text clears itself after a while, so an old result does not
  // stay on the page; each close starts the time again.
  useEffect(() => {
    if (closeResult === null) {
      return;
    }
    const statusClearTimeoutId = setTimeout(() => {
      setCloseResult(null);
    }, statusTextDisplayMilliseconds);
    return () => {
      clearTimeout(statusClearTimeoutId);
    };
  }, [closeResult, closedFormCount]);

  /**
   * Keep how a form closed and where the focus goes next.
   *
   * @param newCloseResult - How the form closed.
   * @param getFocusTarget - Gives the element that takes the focus.
   */
  function showCloseResult(
    newCloseResult: CloseResult,
    getFocusTarget: FocusTargetGetter,
  ) {
    getFocusTargetRef.current = getFocusTarget;
    setCloseResult(newCloseResult);
    setClosedFormCount((previousCount) => previousCount + 1);
  }

  /** Remove the status text, for example when a form opens again. */
  function clearCloseResult() {
    setCloseResult(null);
  }

  return { closeResult, showCloseResult, clearCloseResult };
}
