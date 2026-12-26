"use client";

import { useEffect, useRef, type FocusEvent } from "react";

import { knowledgeSourcesTitleId } from "@/features/admin/hooks/useKnowledgeSourceForms";

/**
 * Move the focus to the page title when a new list took away the card that
 * had it, for example because its status no longer fits the filter. Without
 * this the focus would be lost. A focus that is still somewhere never moves.
 *
 * @param shownList - The shown list; a new value means a new list.
 * @returns The handlers for the element around the list.
 */
export function useFocusAfterCardLeft(shownList: unknown) {
  const focusedElementRef = useRef<Element | null>(null);

  useEffect(() => {
    const focusedElement = focusedElementRef.current;
    if (
      focusedElement !== null &&
      !focusedElement.isConnected &&
      document.activeElement === document.body
    ) {
      document.getElementById(knowledgeSourcesTitleId)?.focus();
    }
  }, [shownList]);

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
