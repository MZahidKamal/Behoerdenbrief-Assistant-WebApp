import { vi } from "vitest";

// The media query that the theme code reads.
const darkColourSchemeQuery = "(prefers-color-scheme: dark)";

/** Controls the system setting of a fake from installFakeMatchMedia. */
export type FakeMatchMediaControl = {
  /** Changes the system setting and tells every "change" listener. */
  setSystemPrefersDark: (prefersDark: boolean) => void;
};

/**
 * Puts a fake window.matchMedia in place: jsdom has none. Only the dark
 * colour scheme query can match; every other query never matches. Undo
 * it with vi.unstubAllGlobals() after the test.
 *
 * @param prefersDarkAtStart - Whether the system asks for a dark theme.
 * @returns The control to change the system setting later.
 */
export function installFakeMatchMedia(
  prefersDarkAtStart: boolean,
): FakeMatchMediaControl {
  let systemPrefersDark = prefersDarkAtStart;
  const changeListeners = new Set<() => void>();

  vi.stubGlobal("matchMedia", (mediaQuery: string) => ({
    get matches() {
      return systemPrefersDark && mediaQuery === darkColourSchemeQuery;
    },
    media: mediaQuery,
    addEventListener: (eventName: string, listener: () => void) => {
      if (eventName === "change") {
        changeListeners.add(listener);
      }
    },
    removeEventListener: (eventName: string, listener: () => void) => {
      if (eventName === "change") {
        changeListeners.delete(listener);
      }
    },
  }));

  return {
    setSystemPrefersDark(prefersDark: boolean) {
      systemPrefersDark = prefersDark;
      changeListeners.forEach((notifyListener) => notifyListener());
    },
  };
}
