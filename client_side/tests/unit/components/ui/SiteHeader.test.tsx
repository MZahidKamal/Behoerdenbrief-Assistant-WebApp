/**
 * Component tests for the site header.
 * The header reads its texts with useTranslations, so each test renders
 * it inside NextIntlClientProvider with a real message file. The
 * language switch inside calls a Server Action, which is a mock here.
 */
import { render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import { SiteHeader } from "@/components/ui/SiteHeader";
import type { SupportedLocale } from "@/i18n/locale-settings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

vi.mock("@/i18n/locale-cookie-action", () => ({
  saveLocaleChoiceInCookie: vi.fn(),
}));

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

/**
 * Render the site header in one UI language.
 *
 * @param locale - The current UI language.
 */
function renderSiteHeader(locale: SupportedLocale) {
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <SiteHeader />
    </NextIntlClientProvider>,
  );
}

describe("SiteHeader", () => {
  it.each<SupportedLocale>(["en", "bn"])(
    "test_render_site_header_shows_app_name_in_banner_when_locale_is_%s",
    (locale) => {
      // Act
      renderSiteHeader(locale);

      // Assert
      const bannerElement = screen.getByRole("banner");
      expect(within(bannerElement).getByText("Behördenbrief Assistant")).toBeDefined();
    },
  );

  it.each<[SupportedLocale, string]>([
    ["en", "Language: EN"],
    ["bn", "ভাষা: বাং"],
  ])(
    "test_render_site_header_shows_language_switch_in_banner_when_locale_is_%s",
    (locale, triggerName) => {
      // Act
      renderSiteHeader(locale);

      // Assert
      const bannerElement = screen.getByRole("banner");
      expect(within(bannerElement).getByRole("button", { name: triggerName })).toBeDefined();
    },
  );
});
