/**
 * Component tests for the language switch.
 * The switch reads its texts with useTranslations, so each test renders
 * it inside NextIntlClientProvider with a real message file. The Server
 * Action only works inside the Next.js server, so it is a mock.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LanguageSwitch } from "@/components/ui/LanguageSwitch";
import type { SupportedLocale } from "@/i18n/locale-settings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

// The mocked Server Action. vi.hoisted makes it exist before the
// vi.mock factory runs.
const fakeLocaleCookieAction = vi.hoisted(() => ({
  saveLocaleChoiceInCookie: vi.fn(),
}));

vi.mock("@/i18n/locale-cookie-action", () => fakeLocaleCookieAction);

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
});
