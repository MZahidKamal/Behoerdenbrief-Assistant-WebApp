/**
 * Hook that gives the height of the user area navigation to the page
 * (TASKS T-458). Below 768px the navigation lies over the bottom of the
 * window; app/globals.css keeps this height free at the end of the page and
 * when the focus scrolls an element into view (WCAG 2.4.11).
 */
import { type RefObject, useLayoutEffect } from "react";

/** The CSS variable on `<html>`; app/globals.css reads it. */
const heightVariableName = "--bottom-navigation-height";

/**
 * Keep the CSS variable at the height of the navigation. The height is
 * measured, because long texts or more items wrap to a second line. The
 * variable goes away with the navigation, so no other page keeps the space.
 *
 * @param navigationRef - The navigation element.
 */
export function useBottomNavigationHeight(
  navigationRef: RefObject<HTMLElement | null>,
): void {
  useLayoutEffect(() => {
    const navigation = navigationRef.current;
    if (navigation === null) {
      return;
    }
    const rootStyle = document.documentElement.style;
    // The browser calls this once right after `observe`, then on each change.
    const sizeObserver = new ResizeObserver(() => {
      const { height } = navigation.getBoundingClientRect();
      rootStyle.setProperty(heightVariableName, `${Math.ceil(height)}px`);
    });
    // With its padding, because that holds the safe area of the phone.
    sizeObserver.observe(navigation, { box: "border-box" });

    return () => {
      sizeObserver.disconnect();
      rootStyle.removeProperty(heightVariableName);
    };
  }, [navigationRef]);
}
