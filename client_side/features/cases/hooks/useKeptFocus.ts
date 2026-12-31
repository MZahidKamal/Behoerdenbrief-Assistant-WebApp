/**
 * Hook for a part of a page whose focused element can vanish, for example a
 * "Try again" button or the choice of a case that is gone. Without a rule
 * the browser gives the focus to the body, and a keyboard user starts at the
 * top of the page again (SCREENS §2.3).
 */
import { useEffect, useRef } from "react";

/** The two handlers for the element around the part. */
export type KeptFocusHandlers = {
  onFocus: () => void;
  onBlur: () => void;
};

/**
 * Move the focus to another element when the focused one vanished. A user
 * who left the part keeps the own place.
 *
 * @param nextFocusIds - The ids of the elements that can take the focus; the
 *   first one that is in the page gets it.
 * @returns The handlers for the element around the part.
 */
export function useKeptFocus(
  nextFocusIds: readonly string[],
): KeptFocusHandlers {
  // React sends no blur event for an element that it removes itself, so this
  // stays true when the focused element vanished.
  const isFocusInside = useRef(false);

  // It runs after every render, because any of them can remove the element.
  useEffect(() => {
    if (!isFocusInside.current || document.activeElement !== document.body) {
      return;
    }
    isFocusInside.current = false;
    nextFocusIds
      .map((elementId) => document.getElementById(elementId))
      .find((element) => element !== null)
      ?.focus();
  });

  return {
    onFocus: () => {
      isFocusInside.current = true;
    },
    onBlur: () => {
      isFocusInside.current = false;
    },
  };
}
