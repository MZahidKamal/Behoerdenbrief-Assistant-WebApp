/**
 * Component tests for ThemePreferenceProvider (TASKS T-437).
 *
 * Limit: jsdom cannot prove the React warning about a script tag. The
 * provider renders its script tag only on the server through
 * useServerInsertedHTML, which is mocked here, and React's reset of
 * <html> after the Strict Mode remount does not happen in a test
 * container. The proof for both is the development server spec in
 * tests/e2e-development/.
 */
import { act, fireEvent, render, screen } from "@testing-library/react";
import { isValidElement, StrictMode, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type * as ThemePreferenceModule from "@/lib/ThemePreferenceProvider";
import { installFakeMatchMedia } from "@/tests/support/fake-match-media";

// The mock is created before vi.mock runs, so every fresh module load
// gets the same mock function.
const { useServerInsertedHTMLMock } = vi.hoisted(() => ({
  useServerInsertedHTMLMock: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useServerInsertedHTML: useServerInsertedHTMLMock,
}));

// The provider keeps a choice made while storage is blocked in a module
// variable. Each test loads the provider module fresh (beforeEach), so no
// test sees a choice of another test. The provider, the hook and the
// constants all come from that one fresh load, so they share one context.
let ThemePreferenceProvider: typeof ThemePreferenceModule.ThemePreferenceProvider;
let themePreferenceScriptPath: string;
let themePreferenceStorageKey: string;
let useThemePreference: typeof ThemePreferenceModule.useThemePreference;

/**
 * Shows the provider's values and two buttons to change the choice.
 *
 * @returns The probe.
 */
function ThemePreferenceProbe() {
  const { themePreference, resolvedTheme, setThemePreference } =
    useThemePreference();
  return (
    <div>
      <p>Preference: {themePreference ?? "unknown"}</p>
      <p>Resolved: {resolvedTheme ?? "unknown"}</p>
      <button type="button" onClick={() => setThemePreference("dark")}>
        Choose dark
      </button>
      <button type="button" onClick={() => setThemePreference("system")}>
        Choose system
      </button>
    </div>
  );
}

/**
 * Renders the provider with the probe in React Strict Mode.
 */
function renderProviderInStrictMode() {
  render(
    <StrictMode>
      <ThemePreferenceProvider>
        <ThemePreferenceProbe />
      </ThemePreferenceProvider>
    </StrictMode>,
  );
}

/**
 * Makes every storage access throw, like strict privacy settings do.
 */
function blockStorage() {
  const throwStorageBlocked = () => {
    throw new DOMException("Storage is blocked.", "SecurityError");
  };
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(
    throwStorageBlocked,
  );
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(
    throwStorageBlocked,
  );
}

describe("ThemePreferenceProvider", () => {
  beforeEach(async () => {
    // A fresh provider module per test: a kept choice of the last test
    // is gone.
    vi.resetModules();
    ({
      ThemePreferenceProvider,
      themePreferenceScriptPath,
      themePreferenceStorageKey,
      useThemePreference,
    } = await import("@/lib/ThemePreferenceProvider"));
    installFakeMatchMedia(false);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    useServerInsertedHTMLMock.mockReset();
    localStorage.clear();
    document.documentElement.className = "";
    document.documentElement.removeAttribute("style");
  });

  it("test_insert_theme_script_returns_one_blocking_script_tag_only_once", () => {
    // Arrange
    render(
      <ThemePreferenceProvider>
        <p>Child content</p>
      </ThemePreferenceProvider>,
    );
    const insertServerHtml = useServerInsertedHTMLMock.mock.calls[0][0];

    // Act: Next.js calls the callback on every flush of the page.
    const firstFlushNodes: ReactNode = insertServerHtml();
    const secondFlushNodes: ReactNode = insertServerHtml();

    // Assert: one script tag that loads the file and blocks the parser
    // (no async, no defer), then nothing.
    expect(isValidElement(firstFlushNodes)).toBe(true);
    if (!isValidElement<Record<string, unknown>>(firstFlushNodes)) {
      return;
    }
    expect(firstFlushNodes.type).toBe("script");
    expect(firstFlushNodes.props).toEqual({ src: themePreferenceScriptPath });
    expect(secondFlushNodes).toBeNull();
  });

  it("test_render_provider_logs_no_console_error_in_strict_mode", () => {
    // Arrange
    const consoleErrorSpy = vi
      .spyOn(console, "error")
      .mockImplementation(() => {});

    // Act
    renderProviderInStrictMode();

    // Assert: the calls are compared as a list, so a failure prints
    // every logged message.
    expect(consoleErrorSpy.mock.calls).toEqual([]);
  });

  it("test_render_provider_keeps_dark_class_after_strict_mode_remount", () => {
    // Arrange
    localStorage.setItem(themePreferenceStorageKey, "dark");

    // Act
    renderProviderInStrictMode();

    // Assert
    expect(document.documentElement.className).toBe("dark");
    expect(document.documentElement.style.colorScheme).toBe("dark");
    expect(screen.getByText("Preference: dark")).toBeDefined();
  });

  it("test_render_provider_shows_dark_system_theme_when_nothing_is_stored", () => {
    // Arrange
    installFakeMatchMedia(true);

    // Act
    renderProviderInStrictMode();

    // Assert
    expect(document.documentElement.className).toBe("dark");
    expect(screen.getByText("Preference: system")).toBeDefined();
    expect(screen.getByText("Resolved: dark")).toBeDefined();
  });

  it("test_render_provider_falls_back_to_system_when_storage_is_blocked", () => {
    // Arrange
    installFakeMatchMedia(true);
    blockStorage();

    // Act
    renderProviderInStrictMode();

    // Assert
    expect(document.documentElement.className).toBe("dark");
    expect(screen.getByText("Preference: system")).toBeDefined();
  });

  it("test_render_provider_treats_unknown_stored_value_as_system", () => {
    // Arrange
    localStorage.setItem(themePreferenceStorageKey, "purple");

    // Act
    renderProviderInStrictMode();

    // Assert
    expect(screen.getByText("Preference: system")).toBeDefined();
    expect(document.documentElement.className).toBe("light");
  });

  it("test_render_provider_keeps_other_html_classes", () => {
    // Arrange: the root layout puts the font and layout classes on <html>.
    document.documentElement.className = "font-variables antialiased";
    localStorage.setItem(themePreferenceStorageKey, "dark");

    // Act
    renderProviderInStrictMode();

    // Assert
    expect(document.documentElement.className).toBe(
      "font-variables antialiased dark",
    );
  });

  it("test_choose_dark_stores_choice_and_sets_dark_class", () => {
    // Arrange
    renderProviderInStrictMode();

    // Act
    fireEvent.click(screen.getByText("Choose dark"));

    // Assert
    expect(localStorage.getItem(themePreferenceStorageKey)).toBe("dark");
    expect(document.documentElement.className).toBe("dark");
    expect(screen.getByText("Preference: dark")).toBeDefined();
  });

  it("test_choose_dark_works_on_the_page_when_storage_is_blocked", () => {
    // Arrange: a fresh module starts with System, so only the click below
    // can bring Dark.
    blockStorage();
    renderProviderInStrictMode();
    expect(document.documentElement.className).toBe("light");
    expect(screen.getByText("Preference: system")).toBeDefined();

    // Act
    fireEvent.click(screen.getByText("Choose dark"));

    // Assert
    expect(document.documentElement.className).toBe("dark");
    expect(screen.getByText("Preference: dark")).toBeDefined();
  });

  it("test_system_choice_follows_system_setting_change", () => {
    // Arrange
    const fakeMatchMediaControl = installFakeMatchMedia(false);
    renderProviderInStrictMode();

    // Act
    act(() => {
      fakeMatchMediaControl.setSystemPrefersDark(true);
    });

    // Assert
    expect(document.documentElement.className).toBe("dark");
    expect(screen.getByText("Resolved: dark")).toBeDefined();
  });

  it("test_storage_event_from_other_tab_changes_the_theme", () => {
    // Arrange
    renderProviderInStrictMode();

    // Act: another tab stores Dark; the browser tells this tab.
    act(() => {
      localStorage.setItem(themePreferenceStorageKey, "dark");
      window.dispatchEvent(
        new StorageEvent("storage", {
          key: themePreferenceStorageKey,
          newValue: "dark",
        }),
      );
    });

    // Assert
    expect(document.documentElement.className).toBe("dark");
  });

  it("test_theme_change_turns_transitions_off_while_styles_update", () => {
    // Arrange: record whether "theme-changing" is on <html> when the
    // provider reads a computed style during the change.
    renderProviderInStrictMode();
    const chooseDarkButton = screen.getByText("Choose dark");
    const transitionsOffAtStyleRead: boolean[] = [];
    const originalGetComputedStyle = window.getComputedStyle.bind(window);
    vi.spyOn(window, "getComputedStyle").mockImplementation((element) => {
      transitionsOffAtStyleRead.push(
        document.documentElement.classList.contains("theme-changing"),
      );
      return originalGetComputedStyle(element);
    });

    // Act
    fireEvent.click(chooseDarkButton);
    vi.mocked(window.getComputedStyle).mockRestore();

    // Assert: off during the style read, gone afterwards.
    expect(transitionsOffAtStyleRead).toEqual([true]);
    expect(document.documentElement.className).toBe("dark");
  });

  it("test_use_theme_preference_throws_outside_the_provider", () => {
    // Arrange: React logs the thrown error; keep the output clean.
    vi.spyOn(console, "error").mockImplementation(() => {});

    // Act and Assert
    expect(() => render(<ThemePreferenceProbe />)).toThrow(
      "useThemePreference must be used inside ThemePreferenceProvider.",
    );
  });
});
