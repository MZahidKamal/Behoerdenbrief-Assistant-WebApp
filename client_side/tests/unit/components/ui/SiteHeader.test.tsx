/**
 * Component tests for the site header.
 * The header reads its texts with useTranslations, so each test renders
 * it inside NextIntlClientProvider with a real message file. The
 * language switch inside calls a Server Action, which is a mock here.
 */
import { render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SiteHeader } from "@/components/ui/SiteHeader";
import type { SupportedLocale } from "@/i18n/locale-settings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

vi.mock("@/i18n/locale-cookie-action", () => ({
  saveLocaleChoiceInCookie: vi.fn(),
}));

// The real Logout button needs the login session and the query client;
// it has its own tests (LogoutButton.test.tsx). Here a stub shows where
// the header puts it.
vi.mock("@/features/users/components/LogoutButton", () => ({
  LogoutButton: () => <button type="button">Logout stub</button>,
}));

// The real LogoutArea is around the header; it gets a fake logout
// mutation and a logged-in user. LogoutArea.test.tsx tests it with the
// real mutation.
const fakeLogOutState = vi.hoisted(() => ({ isError: false }));

vi.mock("@/features/users/hooks/useLogOut", () => ({
  useLogOut: () => ({ isError: fakeLogOutState.isError, reset: () => undefined }),
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({ status: "authenticated" }),
}));

beforeEach(() => {
  fakeLogOutState.isError = false;
});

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

  it("test_render_site_header_shows_logout_button_before_language_switch", () => {
    // Act
    renderSiteHeader("en");

    // Assert
    const bannerElement = screen.getByRole("banner");
    const buttonNames = within(bannerElement)
      .getAllByRole("button")
      .map((buttonElement) => buttonElement.textContent);
    expect(buttonNames).toEqual(["Logout stub", "EN"]);
  });

  it("test_render_site_header_marks_app_name_as_german_in_both_locales", () => {
    // Act
    renderSiteHeader("bn");

    // Assert: site header spec.md §3.1, lang="de", 15px (16px from 768px).
    const appNameElement = screen.getByText("Behördenbrief Assistant");
    const appNameClassNames = Array.from(appNameElement.classList);
    expect(appNameElement.getAttribute("lang")).toBe("de");
    expect(appNameClassNames).toContain("text-[15px]");
    expect(appNameClassNames).toContain("md:text-base");
    expect(appNameClassNames).toContain("text-foreground");
  });

  it("test_render_site_header_is_56px_high_when_rendered", () => {
    // Act
    renderSiteHeader("en");

    // Assert: site header spec.md §3.1.
    const bannerClassNames = Array.from(screen.getByRole("banner").classList);
    expect(bannerClassNames).toContain("h-14");
  });

  it("test_render_site_header_shows_logout_error_under_banner_when_failed", () => {
    // Arrange
    fakeLogOutState.isError = true;

    // Act
    renderSiteHeader("en");

    // Assert: after the banner, not inside it, with role="alert".
    const bannerElement = screen.getByRole("banner");
    const alertElement = screen.getByRole("alert");
    const alertPosition = bannerElement.compareDocumentPosition(alertElement);
    expect(alertPosition & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(0);
    expect(bannerElement.contains(alertElement)).toBe(false);
    expect(alertElement.textContent).toBe(englishMessages.logout.errorText);
  });
});
