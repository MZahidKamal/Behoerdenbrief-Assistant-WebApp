"use client";

import { useServerInsertedHTML } from "next/navigation";
import {
  createContext,
  useContext,
  useLayoutEffect,
  useMemo,
  useRef,
  useSyncExternalStore,
  type ReactNode,
} from "react";

/** The three choices of the theme switch (Design System v2.1 §3.1). */
export type ThemePreference = "light" | "dark" | "system";

/** The theme the page shows: System resolved to light or dark. */
export type ResolvedTheme = "light" | "dark";

/** Storage key of the choice. public/theme-preference.js reads the same key. */
export const themePreferenceStorageKey = "theme";

/** Path of the script that sets the theme class before the first paint. */
export const themePreferenceScriptPath = "/theme-preference.js";

// Media query of a dark system setting.
const darkColourSchemeQuery = "(prefers-color-scheme: dark)";

/**
 * What the provider gives to the theme switch. Both values are undefined
 * until the provider runs in the browser: the server cannot know them.
 */
type ThemePreferenceContextValue = {
  themePreference: ThemePreference | undefined;
  resolvedTheme: ResolvedTheme | undefined;
  setThemePreference: (themePreference: ThemePreference) => void;
};

const ThemePreferenceContext =
  createContext<ThemePreferenceContextValue | null>(null);

// Listeners of this page that wait for a new choice. The "storage" event
// reports only changes made in other tabs.
const themePreferenceChangeListeners = new Set<() => void>();

// When the browser blocks storage (for example strict privacy settings),
// the choice is kept here until the page is reloaded.
let themePreferenceWithoutStorage: ThemePreference = "system";

/**
 * Tells whether a stored value is one of the three choices.
 *
 * @param storedValue - The value read from storage.
 * @returns True for "light", "dark" and "system".
 */
function isThemePreference(
  storedValue: string | null,
): storedValue is ThemePreference {
  return (
    storedValue === "light" ||
    storedValue === "dark" ||
    storedValue === "system"
  );
}

/**
 * Reads this browser's choice. A missing or unknown value means System.
 *
 * @returns The stored choice.
 */
function readStoredThemePreference(): ThemePreference {
  try {
    const storedValue = window.localStorage.getItem(themePreferenceStorageKey);
    return isThemePreference(storedValue) ? storedValue : "system";
  } catch {
    return themePreferenceWithoutStorage;
  }
}

/**
 * Stores a new choice for this browser and tells every listener.
 *
 * @param themePreference - The chosen theme.
 */
function storeThemePreference(themePreference: ThemePreference) {
  themePreferenceWithoutStorage = themePreference;
  try {
    window.localStorage.setItem(themePreferenceStorageKey, themePreference);
  } catch {
    // Blocked storage: the choice above holds until the page is reloaded.
  }
  themePreferenceChangeListeners.forEach((notifyListener) => notifyListener());
}

/**
 * Listens for a new choice in this tab and in other tabs.
 *
 * @param onThemePreferenceChange - Called after every change.
 * @returns A function that stops listening.
 */
function subscribeToThemePreference(onThemePreferenceChange: () => void) {
  themePreferenceChangeListeners.add(onThemePreferenceChange);
  window.addEventListener("storage", onThemePreferenceChange);
  return () => {
    themePreferenceChangeListeners.delete(onThemePreferenceChange);
    window.removeEventListener("storage", onThemePreferenceChange);
  };
}

/**
 * Listens for a change of the system's light or dark setting.
 *
 * @param onSystemColourSchemeChange - Called after every change.
 * @returns A function that stops listening.
 */
function subscribeToSystemColourScheme(onSystemColourSchemeChange: () => void) {
  const darkColourSchemeMediaQuery = window.matchMedia(darkColourSchemeQuery);
  darkColourSchemeMediaQuery.addEventListener(
    "change",
    onSystemColourSchemeChange,
  );
  return () => {
    darkColourSchemeMediaQuery.removeEventListener(
      "change",
      onSystemColourSchemeChange,
    );
  };
}

/**
 * Reads the system's setting.
 *
 * @returns True when the system asks for a dark theme.
 */
function readSystemPrefersDarkColourScheme(): boolean {
  return window.matchMedia(darkColourSchemeQuery).matches;
}

/**
 * The value on the server and during hydration: not known yet.
 *
 * @returns Always undefined.
 */
function readNothingBeforeHydration(): undefined {
  return undefined;
}

/**
 * Puts the theme class and the color-scheme on <html>, like
 * public/theme-preference.js does before the first paint. While the class
 * changes, the class "theme-changing" turns every transition off
 * (app/globals.css), so the colours change at once and not each at the
 * speed of its own transition.
 *
 * @param resolvedTheme - The theme to show.
 */
function applyThemeClass(resolvedTheme: ResolvedTheme) {
  const rootElement = document.documentElement;
  rootElement.classList.add("theme-changing");
  rootElement.classList.remove("light", "dark");
  rootElement.classList.add(resolvedTheme);
  rootElement.style.colorScheme = resolvedTheme;
  // Reading a computed style makes the browser use the new colours now,
  // while the transitions are still off.
  window.getComputedStyle(rootElement).getPropertyValue("color");
  rootElement.classList.remove("theme-changing");
}

/**
 * Gives the theme choice to the app (TASKS T-437) and sets the theme
 * class on <html>. The choice is stored per browser, never sent to the
 * API (MEMORY D-294).
 *
 * @param props - The provider props.
 * @param props.children - The app content.
 * @returns The provider around the children.
 */
export function ThemePreferenceProvider({ children }: { children: ReactNode }) {
  // The script tag goes into the first HTML of the page once, not on every
  // flush. useServerInsertedHTML renders it only on the server, so React
  // never renders a script tag in the browser.
  const isThemeScriptInsertedRef = useRef(false);
  useServerInsertedHTML(() => {
    if (isThemeScriptInsertedRef.current) {
      return null;
    }
    isThemeScriptInsertedRef.current = true;
    // eslint-disable-next-line @next/next/no-sync-scripts -- the theme class must be set before the first paint; async or defer would show a light flash
    return <script src={themePreferenceScriptPath} />;
  });

  const themePreference = useSyncExternalStore<ThemePreference | undefined>(
    subscribeToThemePreference,
    readStoredThemePreference,
    readNothingBeforeHydration,
  );
  const systemPrefersDarkColourScheme = useSyncExternalStore<
    boolean | undefined
  >(
    subscribeToSystemColourScheme,
    readSystemPrefersDarkColourScheme,
    readNothingBeforeHydration,
  );

  // System follows the system setting; Light and Dark are fixed.
  let resolvedTheme: ResolvedTheme | undefined;
  if (themePreference === "light" || themePreference === "dark") {
    resolvedTheme = themePreference;
  } else if (
    themePreference === "system" &&
    systemPrefersDarkColourScheme !== undefined
  ) {
    resolvedTheme = systemPrefersDarkColourScheme ? "dark" : "light";
  }

  // Sets the class after every change. It also sets it again after the
  // Strict Mode remount in development, which resets <html> to the
  // attributes of the JSX (Next.js guide "Preventing a flash before
  // hydration"). A layout effect runs before the browser paints.
  useLayoutEffect(() => {
    if (resolvedTheme !== undefined) {
      applyThemeClass(resolvedTheme);
    }
  }, [resolvedTheme]);

  const contextValue = useMemo(
    () => ({
      themePreference,
      resolvedTheme,
      setThemePreference: storeThemePreference,
    }),
    [themePreference, resolvedTheme],
  );

  return (
    <ThemePreferenceContext value={contextValue}>
      {children}
    </ThemePreferenceContext>
  );
}

/**
 * Reads the theme choice inside ThemePreferenceProvider.
 *
 * @returns The choice, the shown theme and the function to change it.
 */
export function useThemePreference(): ThemePreferenceContextValue {
  const contextValue = useContext(ThemePreferenceContext);
  if (contextValue === null) {
    throw new Error(
      "useThemePreference must be used inside ThemePreferenceProvider.",
    );
  }
  return contextValue;
}
