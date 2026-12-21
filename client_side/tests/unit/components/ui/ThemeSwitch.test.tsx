/**
 * Component tests for the theme switch (TASKS T-437). Each test renders
 * it inside the real ThemePreferenceProvider and NextIntlClientProvider
 * with a real message file; jsdom has no matchMedia, so a fake one is
 * installed before each test.
 */
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { hydrateRoot } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ThemeSwitch } from "@/components/ui/ThemeSwitch";
import type { SupportedLocale } from "@/i18n/locale-settings";
import {
  ThemePreferenceProvider,
  themePreferenceStorageKey,
} from "@/lib/ThemePreferenceProvider";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { installFakeMatchMedia } from "@/tests/support/fake-match-media";

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

/**
 * The theme switch inside both providers.
 *
 * @param props - The element props.
 * @param props.locale - The current UI language.
 * @returns The switch with its providers.
 */
function ThemeSwitchWithProviders({ locale }: { locale: SupportedLocale }) {
  return (
    <ThemePreferenceProvider>
      <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
        <ThemeSwitch />
      </NextIntlClientProvider>
    </ThemePreferenceProvider>
  );
}

describe("ThemeSwitch", () => {
  beforeEach(() => {
    installFakeMatchMedia(false);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
    document.documentElement.className = "";
    document.documentElement.removeAttribute("style");
  });

  it("test_render_theme_switch_names_trigger_after_stored_choice_in_en", () => {
    // Arrange
    localStorage.setItem(themePreferenceStorageKey, "dark");

    // Act
    render(<ThemeSwitchWithProviders locale="en" />);

    // Assert: the name and one icon (the moon), no visible text.
    const triggerElement = screen.getByRole("button", { name: "Theme: Dark" });
    expect(triggerElement.querySelectorAll("svg")).toHaveLength(1);
    expect(triggerElement.textContent).toBe("");
  });

  it("test_theme_trigger_is_32px_square_with_15px_icon", () => {
    // Arrange
    localStorage.setItem(themePreferenceStorageKey, "dark");

    // Act
    render(<ThemeSwitchWithProviders locale="en" />);

    // Assert: site-header v2.1 design.html, a 32px square header control
    // (44px on touch) with a 15px icon.
    const triggerElement = screen.getByRole("button", { name: "Theme: Dark" });
    expect(Array.from(triggerElement.classList)).toEqual(
      expect.arrayContaining(["size-8", "pointer-coarse:size-11"]),
    );
    expect(Array.from(triggerElement.classList)).not.toContain("size-9");
    const iconClassNames = (
      triggerElement.querySelector("svg")?.getAttribute("class") ?? ""
    ).split(" ");
    expect(iconClassNames).toContain("size-[15px]");
  });

  it("test_theme_trigger_is_borderless_ghost_with_muted_icon", () => {
    // Arrange
    localStorage.setItem(themePreferenceStorageKey, "dark");

    // Act
    render(<ThemeSwitchWithProviders locale="en" />);

    // Assert: site-header v2.1 spec.md §2 and §5, a ghost header control
    // without the --border-strong border (TASKS T-439); the icon is
    // --muted-foreground at rest and --foreground on hover over --accent.
    const triggerClassNames = Array.from(
      screen.getByRole("button", { name: "Theme: Dark" }).classList,
    );
    expect(triggerClassNames).toEqual(
      expect.arrayContaining([
        "text-muted-foreground",
        "hover:text-foreground",
        "hover:bg-accent",
      ]),
    );
    expect(triggerClassNames).not.toContain("border-border-strong");
  });

  it("test_render_theme_switch_names_trigger_in_bengali_when_locale_is_bn", () => {
    // Act
    render(<ThemeSwitchWithProviders locale="bn" />);

    // Assert: System is named after the choice, not the system setting.
    expect(screen.getByRole("button", { name: "থিম: সিস্টেম" })).toBeDefined();
  });

  it("test_open_theme_switch_lists_three_choices_and_checks_current_one", () => {
    // Arrange
    render(<ThemeSwitchWithProviders locale="en" />);

    // Act
    fireEvent.click(screen.getByRole("button", { name: "Theme: System" }));

    // Assert: Light, Dark, System in this order in a group named
    // "Theme"; only the current choice is checked.
    const themeGroup = screen.getByRole("group", { name: "Theme" });
    const itemStates = Array.from(
      themeGroup.querySelectorAll('[role="menuitemradio"]'),
    ).map((itemElement) => [
      itemElement.textContent,
      itemElement.getAttribute("aria-checked"),
    ]);
    expect(itemStates).toEqual([
      ["Light", "false"],
      ["Dark", "false"],
      ["System", "true"],
    ]);
  });

  it("test_choose_dark_in_theme_menu_stores_it_and_renames_the_trigger", () => {
    // Arrange
    render(<ThemeSwitchWithProviders locale="en" />);
    fireEvent.click(screen.getByRole("button", { name: "Theme: System" }));

    // Act
    fireEvent.click(screen.getByRole("menuitemradio", { name: "Dark" }));

    // Assert
    expect(localStorage.getItem(themePreferenceStorageKey)).toBe("dark");
    expect(document.documentElement.className).toBe("dark");
    expect(screen.getByRole("button", { name: "Theme: Dark" })).toBeDefined();
  });

  it("test_escape_returns_focus_to_theme_trigger_after_keyboard_open", async () => {
    // Arrange: a keyboard user focuses the trigger and presses Enter; a
    // browser turns Enter on a button into a click with detail 0.
    render(<ThemeSwitchWithProviders locale="en" />);
    const triggerElement = screen.getByRole("button", {
      name: "Theme: System",
    });
    triggerElement.focus();
    fireEvent.keyDown(triggerElement, { key: "Enter" });
    fireEvent.click(triggerElement, { detail: 0 });
    await screen.findByRole("menu");

    // Act
    fireEvent.keyDown(document.activeElement ?? document.body, {
      key: "Escape",
    });

    // Assert: Design System v2.1 spec.md §3.2.
    await waitFor(() => {
      expect(screen.queryByRole("menu")).toBeNull();
      expect(document.activeElement).toBe(triggerElement);
    });
  });

  it("test_server_render_shows_menu_label_trigger_without_icon", () => {
    // Act: on the server the choice is not known yet.
    const serverHtml = renderToString(<ThemeSwitchWithProviders locale="en" />);

    // Assert: a trigger named by the menu label, with no icon
    // (MEMORY D-297 Q8 A).
    const serverContainer = document.createElement("div");
    serverContainer.innerHTML = serverHtml;
    const triggerElement = serverContainer.querySelector("button");
    expect(triggerElement?.getAttribute("aria-label")).toBe("Theme");
    expect(triggerElement?.querySelector("svg")).toBeNull();
  });

  // Last in the file: it puts its own container on the page.
  it("test_hydrate_theme_switch_logs_no_error_and_then_shows_the_icon", () => {
    // Arrange: the server HTML has the label trigger without an icon; the
    // browser has a stored Dark choice.
    const consoleErrorSpy = vi
      .spyOn(console, "error")
      .mockImplementation(() => {});
    const serverHtml = renderToString(<ThemeSwitchWithProviders locale="en" />);
    localStorage.setItem(themePreferenceStorageKey, "dark");
    const hydrationContainer = document.createElement("div");
    hydrationContainer.innerHTML = serverHtml;
    document.body.append(hydrationContainer);

    // Act
    let hydratedRoot: ReturnType<typeof hydrateRoot> | undefined;
    act(() => {
      hydratedRoot = hydrateRoot(
        hydrationContainer,
        <ThemeSwitchWithProviders locale="en" />,
      );
    });

    // Assert: no hydration mismatch; after hydration the trigger shows
    // the choice and its icon, and <html> has the class.
    expect(consoleErrorSpy.mock.calls).toEqual([]);
    const triggerElement = within(hydrationContainer).getByRole("button", {
      name: "Theme: Dark",
    });
    expect(triggerElement.querySelectorAll("svg")).toHaveLength(1);
    expect(document.documentElement.className).toBe("dark");

    act(() => hydratedRoot?.unmount());
    hydrationContainer.remove();
    consoleErrorSpy.mockRestore();
  });
});
