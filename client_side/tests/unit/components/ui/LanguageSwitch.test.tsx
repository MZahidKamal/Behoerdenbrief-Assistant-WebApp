/**
 * Component tests for the language switch.
 * The switch reads its texts with useTranslations, so each test renders
 * it inside NextIntlClientProvider with a real message file. The Server
 * Action only works inside the Next.js server, so it is a mock.
 */
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LanguageSwitch } from "@/components/ui/LanguageSwitch";
import { LogoutArea } from "@/features/users/components/LogoutArea";
import type { SupportedLocale } from "@/i18n/locale-settings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

// The mocked Server Action. vi.hoisted makes it exist before the
// vi.mock factory runs.
const fakeLocaleCookieAction = vi.hoisted(() => ({
  saveLocaleChoiceInCookie: vi.fn(),
}));

vi.mock("@/i18n/locale-cookie-action", () => fakeLocaleCookieAction);

// The focus tests render the switch as SiteHeader does: inside LogoutArea
// with a logged-in user and a fake logout mutation.
vi.mock("@/features/users/hooks/useLogOut", () => ({
  useLogOut: () => ({ isError: false, reset: () => undefined }),
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({ status: "authenticated" }),
}));

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

/**
 * Render the language switch in one UI language.
 *
 * @param locale - The current UI language.
 */
function renderLanguageSwitch(locale: SupportedLocale) {
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <LanguageSwitch />
    </NextIntlClientProvider>,
  );
}

/**
 * Render the language switch in English and open its menu.
 */
function renderOpenEnglishLanguageSwitch() {
  renderLanguageSwitch("en");
  fireEvent.click(screen.getByRole("button", { name: "Language: EN" }));
}

describe("LanguageSwitch", () => {
  beforeEach(() => {
    fakeLocaleCookieAction.saveLocaleChoiceInCookie.mockReset();
    fakeLocaleCookieAction.saveLocaleChoiceInCookie.mockResolvedValue(undefined);
  });

  it("test_render_language_switch_names_trigger_language_en_when_locale_is_en", () => {
    // Act
    renderLanguageSwitch("en");

    // Assert
    expect(screen.getByRole("button", { name: "Language: EN" })).toBeDefined();
  });

  it("test_render_language_switch_shows_bengali_short_code_when_locale_is_bn", () => {
    // Act
    renderLanguageSwitch("bn");

    // Assert
    const triggerElement = screen.getByRole("button", { name: "ভাষা: বাং" });
    expect(triggerElement.textContent).toBe("বাং");
  });

  it("test_open_language_switch_checks_only_current_language_when_locale_is_en", () => {
    // Act
    renderOpenEnglishLanguageSwitch();

    // Assert
    const englishItem = screen.getByRole("menuitemradio", { name: "English" });
    const bengaliItem = screen.getByRole("menuitemradio", { name: "বাংলা" });
    expect(englishItem.getAttribute("lang")).toBe("en");
    expect(englishItem.getAttribute("aria-checked")).toBe("true");
    expect(bengaliItem.getAttribute("lang")).toBe("bn");
    expect(bengaliItem.getAttribute("aria-checked")).toBe("false");
  });

  it("test_choose_language_saves_bn_when_bengali_is_chosen", async () => {
    // Arrange
    renderOpenEnglishLanguageSwitch();

    // Act
    fireEvent.click(screen.getByRole("menuitemradio", { name: "বাংলা" }));

    // Assert
    await waitFor(() => {
      expect(fakeLocaleCookieAction.saveLocaleChoiceInCookie).toHaveBeenCalledTimes(1);
    });
    expect(fakeLocaleCookieAction.saveLocaleChoiceInCookie).toHaveBeenCalledWith("bn");
  });

  it("test_choose_language_saves_nothing_when_current_language_is_chosen", async () => {
    // Arrange
    renderOpenEnglishLanguageSwitch();

    // Act
    fireEvent.click(screen.getByRole("menuitemradio", { name: "English" }));

    // Assert
    await waitFor(() => {
      expect(screen.queryByRole("menu")).toBeNull();
    });
    expect(fakeLocaleCookieAction.saveLocaleChoiceInCookie).not.toHaveBeenCalled();
  });

  it("test_choose_language_keeps_switch_usable_when_saving_fails", async () => {
    // Arrange
    fakeLocaleCookieAction.saveLocaleChoiceInCookie.mockRejectedValue(
      new Error("Network error"),
    );
    renderOpenEnglishLanguageSwitch();

    // Act
    fireEvent.click(screen.getByRole("menuitemradio", { name: "বাংলা" }));

    // Assert
    await waitFor(() => {
      expect(fakeLocaleCookieAction.saveLocaleChoiceInCookie).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      const triggerElement = screen.getByRole("button", { name: "Language: EN" });
      expect(triggerElement.getAttribute("aria-busy")).toBeNull();
    });
  });

  it("test_choose_language_closes_menu_when_language_is_chosen", async () => {
    // Arrange
    renderOpenEnglishLanguageSwitch();

    // Act
    fireEvent.click(screen.getByRole("menuitemradio", { name: "বাংলা" }));

    // Assert
    await waitFor(() => {
      expect(screen.queryByRole("menu")).toBeNull();
    });
  });

  it("test_render_language_switch_uses_button_corners_when_rendered", () => {
    // Act
    renderLanguageSwitch("en");

    // Assert: spec.md §5.7, the button radius instead of the pill shape.
    const triggerElement = screen.getByRole("button", { name: "Language: EN" });
    const triggerClassNames = Array.from(triggerElement.classList);
    expect(triggerClassNames).toContain("rounded-button");
    expect(triggerClassNames).not.toContain("rounded-full");
  });

  it("test_language_trigger_shows_14px_chevron", () => {
    // Act
    renderLanguageSwitch("en");

    // Assert: site header design.html, a 14px chevron in the 32px header
    // control.
    const triggerElement = screen.getByRole("button", { name: "Language: EN" });
    const chevronClassNames = (
      triggerElement.querySelector(".lucide-chevron-down")?.getAttribute("class") ??
      ""
    ).split(" ");
    expect(chevronClassNames).toContain("size-3.5");
    expect(chevronClassNames).not.toContain("size-4");
  });

  it("test_language_trigger_is_borderless_ghost_with_8px_padding", () => {
    // Act
    renderLanguageSwitch("en");

    // Assert: site-header v2.1 spec.md §2, a ghost header control without
    // the --border-strong border (TASKS T-439), hover --accent, 8px on
    // both sides.
    const triggerClassNames = Array.from(
      screen.getByRole("button", { name: "Language: EN" }).classList,
    );
    expect(triggerClassNames).toEqual(
      expect.arrayContaining(["hover:bg-accent", "px-2"]),
    );
    expect(triggerClassNames).not.toContain("border-border-strong");
    expect(triggerClassNames).not.toContain("hover:bg-card-glass");
  });

  it("test_language_short_code_is_hidden_below_768px", () => {
    // Act
    renderLanguageSwitch("en");

    // Assert: site-header v2.1 spec.md §2, below 768px only the flag and
    // the chevron show; the aria-label keeps the short code.
    const triggerElement = screen.getByRole("button", { name: "Language: EN" });
    const shortCodeElement = within(triggerElement).getByText("EN");
    expect(shortCodeElement.className).toBe("max-md:hidden");
  });

  it("test_language_trigger_chevron_is_subtle_foreground", () => {
    // Act
    renderLanguageSwitch("en");

    // Assert: site-header v2.1 spec.md §5, the chevron is
    // --subtle-foreground on --glass.
    const triggerElement = screen.getByRole("button", { name: "Language: EN" });
    const chevronClassNames = (
      triggerElement.querySelector(".lucide-chevron-down")?.getAttribute("class") ??
      ""
    ).split(" ");
    expect(chevronClassNames).toContain("text-subtle-foreground");
    expect(chevronClassNames).not.toContain("text-muted-foreground");
  });

  it("test_choose_language_shows_muted_trigger_look_only_while_saving", async () => {
    // Arrange: saving never ends, so the switch stays busy.
    fakeLocaleCookieAction.saveLocaleChoiceInCookie.mockReturnValue(
      new Promise<void>(() => undefined),
    );
    renderOpenEnglishLanguageSwitch();
    const triggerElement = screen.getByRole("button", { name: "Language: EN" });
    const idleClassNames = Array.from(triggerElement.classList);

    // Act
    fireEvent.click(screen.getByRole("menuitemradio", { name: "বাংলা" }));

    // Assert: site header spec.md §3.1, --border border and
    // --muted-foreground text; the trigger stays enabled (MEMORY D-247).
    await waitFor(() => {
      expect(triggerElement.getAttribute("aria-busy")).toBe("true");
    });
    const savingClassNames = Array.from(triggerElement.classList);
    expect(savingClassNames).toContain("border-border");
    expect(savingClassNames).toContain("text-muted-foreground");
    expect(savingClassNames).not.toContain("border-border-strong");
    expect(idleClassNames).not.toContain("border-border-strong");
    expect(idleClassNames).not.toContain("border-border");
    expect(triggerElement.hasAttribute("disabled")).toBe(false);
  });

  it("test_choose_language_shows_spinner_instead_of_chevron_while_saving", async () => {
    // Arrange: saving never ends, so the switch stays busy.
    fakeLocaleCookieAction.saveLocaleChoiceInCookie.mockReturnValue(
      new Promise<void>(() => undefined),
    );
    renderOpenEnglishLanguageSwitch();
    const triggerElement = screen.getByRole("button", { name: "Language: EN" });

    // Act
    fireEvent.click(screen.getByRole("menuitemradio", { name: "বাংলা" }));

    // Assert: only the look changes; the name and aria-busy stay as before.
    await waitFor(() => {
      expect(triggerElement.getAttribute("aria-busy")).toBe("true");
    });
    expect(triggerElement.querySelector(".animate-spin")).not.toBeNull();
    expect(triggerElement.querySelector(".lucide-chevron-down")).toBeNull();
  });

  /**
   * Render the switch as SiteHeader does, with a page link after the
   * header (the dashboard has a Profile link).
   *
   * @returns The trigger button.
   */
  function renderLanguageSwitchInHeader(): HTMLElement {
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <LogoutArea>
          <header>
            <LanguageSwitch />
          </header>
        </LogoutArea>
        <main>
          <a href="/profile">Profile</a>
        </main>
      </NextIntlClientProvider>,
    );
    return screen.getByRole("button", { name: "Language: EN" });
  }

  /**
   * Click like a mouse in a browser: a button takes the focus on
   * mousedown unless the default is prevented (jsdom does not do this).
   *
   * @param element - The element to click.
   */
  function clickLikeBrowserMouse(element: HTMLElement) {
    fireEvent.pointerDown(element, { pointerType: "mouse", button: 0 });
    if (fireEvent.mouseDown(element, { button: 0, detail: 1 })) {
      element.focus();
    }
    fireEvent.pointerUp(element, { pointerType: "mouse", button: 0 });
    fireEvent.mouseUp(element, { button: 0, detail: 1 });
    fireEvent.click(element, { button: 0, detail: 1 });
  }

  /**
   * Press Esc in the open menu and wait until it is closed.
   */
  async function closeMenuWithEscape() {
    await waitFor(() => expect(screen.queryByRole("menu")).not.toBeNull());
    fireEvent.keyDown(document.activeElement ?? document.body, {
      key: "Escape",
    });
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
  }

  it("test_escape_returns_focus_to_trigger_when_menu_opened_by_keyboard", async () => {
    // Arrange: a keyboard user focuses the trigger and presses Enter; a
    // browser turns Enter on a button into a click with detail 0.
    const triggerElement = renderLanguageSwitchInHeader();
    triggerElement.focus();
    fireEvent.keyDown(triggerElement, { key: "Enter" });
    fireEvent.click(triggerElement, { detail: 0 });

    // Act
    await closeMenuWithEscape();

    // Assert: site header spec.md §3.2.
    await waitFor(() => expect(document.activeElement).toBe(triggerElement));
  });

  it("test_escape_returns_focus_to_trigger_when_menu_opened_by_pointer", async () => {
    // Arrange
    const triggerElement = renderLanguageSwitchInHeader();
    // The focus was on a page link before the click, as in the hand test.
    screen.getByRole("link", { name: "Profile" }).focus();
    clickLikeBrowserMouse(triggerElement);

    // Act
    await closeMenuWithEscape();

    // Assert: site header spec.md §3.2.
    await waitFor(() => expect(document.activeElement).toBe(triggerElement));
  });
});
