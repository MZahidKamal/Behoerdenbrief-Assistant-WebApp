"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

/**
 * Content that exists only while its page is open (MEMORY D-353). Next.js
 * keeps a page that the user left, hidden and with its state. Names, email
 * addresses and a search text must not stay there, so the content is removed,
 * and every visit starts with a new one.
 *
 * @param props - The component props.
 * @param props.children - The content of the page.
 * @returns The content, or null while the page is hidden.
 */
export function OpenPageContent({ children }: { children: ReactNode }) {
  const [isOpen, setIsOpen] = useState(true);
  const removeTimerRef = useRef<ReturnType<typeof setTimeout>>(undefined);

  // The effect ends when the page is hidden. The timer lets React Strict Mode
  // run the effect twice: the second run stops the removal.
  useEffect(() => {
    clearTimeout(removeTimerRef.current);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the page is shown again; only an effect can tell this
    setIsOpen(true);
    return () => {
      removeTimerRef.current = setTimeout(() => {
        setIsOpen(false);
      }, 0);
    };
  }, []);

  return isOpen ? children : null;
}
