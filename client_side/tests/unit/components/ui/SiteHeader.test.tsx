/**
 * Component tests for the site header.
 * The header reads its texts with useTranslations, so each test renders
 * it inside NextIntlClientProvider with a real message file.
 */
import { render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import { SiteHeader } from "@/components/ui/SiteHeader";
import type { SupportedLocale } from "@/i18n/locale-settings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

describe("SiteHeader", () => {
  it.each<SupportedLocale>(["en", "bn"])(
    "test_render_site_header_shows_app_name_in_banner_when_locale_is_%s",
    (locale) => {
      // Act
      render(
        <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
          <SiteHeader />
        </NextIntlClientProvider>,
      );

      // Assert
      const bannerElement = screen.getByRole("banner");
      expect(within(bannerElement).getByText("Behördenbrief Assistant")).toBeDefined();
    },
  );
});
