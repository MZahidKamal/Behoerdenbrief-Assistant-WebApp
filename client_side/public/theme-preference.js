// Theme before the first paint (TASKS T-437, Design System v2.1 spec.md
// §3.1, §6). lib/ThemePreferenceProvider.tsx loads this file with a
// blocking <script src> in the first HTML of a page, so the browser runs
// it before it paints the page. A file instead of an inline script: the
// app uses no dangerouslySetInnerHTML (SECURITY §12), and a later
// Content-Security-Policy can allow it as a same-origin script.
//
// Fixed code with no user input: it reads only this browser's stored
// choice and the system setting. Keep the storage key and the class names
// equal to lib/ThemePreferenceProvider.tsx.
(function applyStoredThemePreference() {
  const themePreferenceStorageKey = "theme";
  const darkColourSchemeQuery = "(prefers-color-scheme: dark)";

  // Only "light" and "dark" are taken from storage. Anything else, a
  // missing value or blocked storage (for example strict privacy
  // settings) means System.
  let storedThemePreference = null;
  try {
    storedThemePreference = window.localStorage.getItem(
      themePreferenceStorageKey,
    );
  } catch {
    storedThemePreference = null;
  }

  let resolvedTheme = storedThemePreference;
  if (resolvedTheme !== "light" && resolvedTheme !== "dark") {
    resolvedTheme = window.matchMedia(darkColourSchemeQuery).matches
      ? "dark"
      : "light";
  }

  // One theme class on <html>; the browser's own controls and scrollbars
  // follow the theme through color-scheme.
  const rootElement = document.documentElement;
  rootElement.classList.remove("light", "dark");
  rootElement.classList.add(resolvedTheme);
  rootElement.style.colorScheme = resolvedTheme;
})();
