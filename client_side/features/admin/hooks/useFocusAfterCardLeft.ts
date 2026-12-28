"use client";

import { useEffect, useRef, type FocusEvent } from "react";

/**
 * Move the focus to the page title when a new list took away the card that
 * had it, for example because its status no longer fits the filter. Without
 * this the focus would be lost. A focus that is still somewhere never moves.
 *
 * @param shownList - The shown list; a new value means a new list.
 * @param pageTitleId - The id of the page title, which can take the focus.
 * @returns The handlers for the element around the list.
 */
export function useFocusAfterCardLeft(shownList: unknown, pageTitleId: string) {
  const focusedElementRef = useRef<Element | null>(null);

  useEffect(() => {
    const focusedElement = focusedElementRef.current;
    if (
      focusedElement !== null &&
      !focusedElement.isConnected &&
      document.activeElement === document.body
    ) {
      document.getElementById(pageTitleId)?.focus();
    }
  }, [shownList, pageTitleId]);

  return {
    onFocus: (event: FocusEvent) => {
      focusedElementRef.current = event.target;
    },
    // React sends no blur for an element that it removes itself.
    onBlur: () => {
      focusedElementRef.current = null;
    },
  };
}
