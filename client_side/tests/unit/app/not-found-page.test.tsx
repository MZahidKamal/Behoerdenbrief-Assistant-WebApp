/**
 * Component tests for the not-found page (SCREENS S-25, MEMORY D-235).
 * The page reads its texts with useTranslations, so the tests render it
 * inside NextIntlClientProvider with the real message files.
 * generateMetadata uses next-intl/server, which only works inside the
 * Next.js build, so the tests use a fake with real translations.
 */
import { render } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import NotFoundPage, { generateMetadata } from "@/app/not-found";
import type { SupportedLocale } from "@/i18n/locale-settings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

// The UI language of the fake request. vi.hoisted makes it exist before
// the vi.mock factory runs.
const fakeRequest = vi.hoisted(() => ({ locale: "en" as SupportedLocale }));

// getTranslations uses the real translator with the message file of the
// test's language.
vi.mock("next-intl/server", async () => {
  const { createTranslator } = await import("next-intl");
  const messagesByLocale = {
    en: (await import("@/messages/en.json")).default,
    bn: (await import("@/messages/bn.json")).default,
  };
  return {
    getTranslations: async (namespace: "notFound") =>
      createTranslator({
        locale: fakeRequest.locale,
        messages: messagesByLocale[fakeRequest.locale],
        namespace,
      }),
  };
});

// The login state that the link reads.
const fakeAuthSession = vi.hoisted(() => ({ status: "unauthenticated" }));
vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => fakeAuthSession,
}));

/**
 * Render the not-found page in one UI language.
 *
 * @param locale - The UI language.
 * @returns The element that holds the rendered page.
 */
function renderNotFoundPage(locale: SupportedLocale): HTMLElement {
  const messages = locale === "bn" ? bengaliMessages : englishMessages;
  const { container } = render(
    <NextIntlClientProvider locale={locale} messages={messages}>
      <NotFoundPage />
    </NextIntlClientProvider>,
  );
  return container;
}

/**
 * Read the texts of every element that matches a selector.
 *
 * @param container - The element that holds the rendered page.
 * @param selector - The CSS selector.
 * @returns The text of each matching element, in order.
 */
function readTexts(container: HTMLElement, selector: string): string[] {
  return Array.from(container.querySelectorAll(selector)).map(
    (element) => element.textContent,
  );
}

describe("NotFoundPage", () => {
  it("test_render_not_found_page_shows_heading_and_text_when_locale_is_en", () => {
    // Act
    const container = renderNotFoundPage("en");

    // Assert
    expect(readTexts(container, "h1")).toEqual([englishMessages.notFound.title]);
    expect(readTexts(container, "p")).toEqual([englishMessages.notFound.text]);
  });

  it.each([
    ["authenticated", "/dashboard"],
    ["unauthenticated", "/login"],
    ["loading", "/login"],
    ["second_factor_required", "/login"],
  ])(
    "test_render_not_found_page_has_one_link_when_session_is_%s",
    (sessionStatus, expectedPath) => {
      // Arrange
      fakeAuthSession.status = sessionStatus;

      // Act
      const container = renderNotFoundPage("en");

      // Assert
      const links = Array.from(container.querySelectorAll("a"));
      expect(links.map((link) => link.getAttribute("href"))).toEqual([
        expectedPath,
      ]);
      expect(links.map((link) => link.textContent)).toEqual([
        englishMessages.notFound.startPageLink,
      ]);
    },
  );

  it("test_render_not_found_page_shows_bengali_texts_when_locale_is_bn", () => {
    // Act
    const container = renderNotFoundPage("bn");

    // Assert
    expect(readTexts(container, "h1")).toEqual([bengaliMessages.notFound.title]);
    expect(readTexts(container, "p")).toEqual([bengaliMessages.notFound.text]);
    expect(readTexts(container, "a")).toEqual([
      bengaliMessages.notFound.startPageLink,
    ]);
  });
});

describe("generateMetadata", () => {
  beforeEach(() => {
    fakeRequest.locale = "en";
  });

  it("test_generate_metadata_returns_not_found_title_when_locale_is_en", async () => {
    // Act
    const metadata = await generateMetadata();

    // Assert
    expect(metadata.title).toBe(englishMessages.notFound.title);
  });

  it("test_generate_metadata_returns_bengali_title_when_locale_is_bn", async () => {
    // Arrange
    fakeRequest.locale = "bn";

    // Act
    const metadata = await generateMetadata();

    // Assert
    expect(metadata.title).toBe(bengaliMessages.notFound.title);
  });
});
