/**
 * Component tests for the site header.
 * The header reads its texts with useTranslations, so each test renders
 * it inside NextIntlClientProvider with a real message file. The
 * language switch inside calls a Server Action, which is a mock here.
 * The theme switch reads the real ThemePreferenceProvider; jsdom has no
 * matchMedia, so a fake one is installed before each test.
 */
import { render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SiteHeader } from "@/components/ui/SiteHeader";
import type { SupportedLocale } from "@/i18n/locale-settings";
import { ThemePreferenceProvider } from "@/lib/ThemePreferenceProvider";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { installFakeMatchMedia } from "@/tests/support/fake-match-media";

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
  installFakeMatchMedia(false);
});

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  document.documentElement.className = "";
  document.documentElement.removeAttribute("style");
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
    <ThemePreferenceProvider>
      <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
        <SiteHeader />
      </NextIntlClientProvider>
    </ThemePreferenceProvider>,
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

  it("test_render_site_header_shows_logout_then_language_then_theme_switch", () => {
    // Act
    renderSiteHeader("en");

    // Assert: the switches are named by their aria-label, the Logout
    // stub by its text (DESIGN_HANDOFF §7.1: theme after language).
    const bannerElement = screen.getByRole("banner");
    const buttonNames = within(bannerElement)
      .getAllByRole("button")
      .map(
        (buttonElement) =>
          buttonElement.getAttribute("aria-label") ?? buttonElement.textContent,
      );
    expect(buttonNames).toEqual([
      "Logout stub",
      "Language: EN",
      "Theme: System",
    ]);
  });

  it("test_render_site_header_marks_app_name_as_german_in_both_locales", () => {
    // Act
    renderSiteHeader("bn");

    // Assert: site-header v2.1 spec.md §2, the German name (lang="de") is
    // one text for screen readers (sr-only); the visible copy is split
    // into two spans and hidden from them.
    const appNameElement = screen
      .getByRole("banner")
      .querySelector('p[lang="de"]');
    const readNameElement = appNameElement?.querySelector(".sr-only");
    const visibleNameElement = appNameElement?.querySelector(
      '[aria-hidden="true"]',
    );
    expect(readNameElement?.textContent).toBe("Behördenbrief Assistant");
    expect(visibleNameElement?.textContent).toBe("BehördenbriefAssistant");
  });

  it("test_render_site_header_shows_app_name_in_serif_with_accent_word", () => {
    // Act
    renderSiteHeader("en");

    // Assert: site-header v2.1 spec.md §2, Instrument Serif 19px (23px
    // from 768px), stacked on two lines below 768px; the last word is
    // italic with the --accent-text to --deadline gradient.
    const visibleNameElement = screen
      .getByRole("banner")
      .querySelector('p[lang="de"] > [aria-hidden="true"]');
    expect(Array.from(visibleNameElement?.classList ?? [])).toEqual(
      expect.arrayContaining([
        "font-serif",
        "text-[19px]",
        "md:text-[23px]",
        "flex-col",
        "md:flex-row",
      ]),
    );
    const accentWordElement = visibleNameElement?.querySelector("em");
    expect(accentWordElement?.textContent).toBe("Assistant");
    expect(Array.from(accentWordElement?.classList ?? [])).toEqual(
      expect.arrayContaining(["italic", "text-accent-gradient"]),
    );
  });

  it("test_render_site_header_wraps_logo_and_name_in_one_named_link", () => {
    // Act
    renderSiteHeader("bn");

    // Assert: site-header v2.2 spec.md §3, one link around the logo and the
    // app name; its name is the app name once, from the sr-only copy.
    const linkElements = within(screen.getByRole("banner")).queryAllByRole("link");
    expect(linkElements).toHaveLength(1);
    const homeLinkElement = within(screen.getByRole("banner")).queryByRole(
      "link",
      { name: "Behördenbrief Assistant" },
    );
    expect(homeLinkElement).toBe(linkElements[0]);
    expect(linkElements[0].querySelectorAll("svg[data-logo-mark]")).toHaveLength(2);
    expect(linkElements[0].querySelectorAll('p[lang="de"]')).toHaveLength(1);
  });

  it("test_render_site_header_hides_both_logo_marks_from_screen_readers", () => {
    // Act
    renderSiteHeader("en");

    // Assert: logo v1.0 spec.md §4, next to the app name the 32px mark is
    // decorative.
    const logoMarkElements = Array.from(
      screen.getByRole("banner").querySelectorAll("svg[data-logo-mark]"),
    );
    expect(logoMarkElements).toHaveLength(2);
    for (const logoMarkElement of logoMarkElements) {
      expect(logoMarkElement.getAttribute("aria-hidden")).toBe("true");
      expect(logoMarkElement.getAttribute("width")).toBe("32");
      expect(logoMarkElement.getAttribute("height")).toBe("32");
    }
  });

  it("test_render_site_header_shows_still_logo_mark_only_with_reduced_motion", () => {
    // Act
    renderSiteHeader("en");

    // Assert: logo v1.0 spec.md §3, the header mark plays once and never
    // loops; CSS cannot stop an SVG animation, so with "reduce motion" the
    // still copy shows in place of the moving one.
    const bannerElement = screen.getByRole("banner");
    const onceMarkElement = bannerElement.querySelector(
      'svg[data-logo-mark="once"]',
    );
    const stillMarkElement = bannerElement.querySelector(
      'svg[data-logo-mark="still"]',
    );
    expect(onceMarkElement?.getAttribute("class")?.split(" ")).toContain(
      "motion-reduce:hidden",
    );
    expect(stillMarkElement?.getAttribute("class")?.split(" ")).toEqual(
      expect.arrayContaining(["hidden", "motion-reduce:block"]),
    );
    const onceAnimationElements = Array.from(
      onceMarkElement?.querySelectorAll("animate") ?? [],
    );
    expect(onceAnimationElements.length).toBeGreaterThan(0);
    expect(
      onceAnimationElements.some((animationElement) =>
        animationElement.hasAttribute("repeatCount"),
      ),
    ).toBe(false);
    expect(stillMarkElement?.querySelectorAll("animate")).toHaveLength(0);
  });

  it("test_render_site_header_uses_glass_bar_without_card_background", () => {
    // Act
    renderSiteHeader("en");

    // Assert: site-header v2.1 spec.md §2, the glass bar with its hairline
    // in place of the --card surface and the bottom border.
    const bannerClassNames = Array.from(screen.getByRole("banner").classList);
    expect(bannerClassNames).toEqual(
      expect.arrayContaining(["glass-bar", "relative"]),
    );
    expect(bannerClassNames).not.toContain("bg-card");
    expect(bannerClassNames).not.toContain("border-b");
  });

  it("test_render_site_header_draws_hairline_as_hidden_element_after_banner", () => {
    // Act
    renderSiteHeader("en");

    // Assert: site-header v2.1 spec.md §2, the 1px glowing hairline under
    // the header is its own decorative element right after the header,
    // outside the blurred glass bar (TASKS T-439).
    const hairlineElement = screen.getByRole("banner").nextElementSibling;
    expect(hairlineElement?.getAttribute("data-slot")).toBe(
      "site-header-hairline",
    );
    expect(hairlineElement?.getAttribute("aria-hidden")).toBe("true");
    expect(Array.from(hairlineElement?.classList ?? [])).toEqual(
      expect.arrayContaining(["header-hairline", "top-16", "h-px"]),
    );
  });

  it("test_render_site_header_content_is_1180px_with_40px_padding", () => {
    // Act
    renderSiteHeader("en");

    // Assert: site-header v2.1 spec.md §2, content up to 1180px with the
    // page padding 16 / 24 / 40px.
    const contentClassNames = Array.from(
      screen.getByRole("banner").firstElementChild?.classList ?? [],
    );
    expect(contentClassNames).toEqual(
      expect.arrayContaining(["max-w-[1180px]", "px-4", "md:px-6", "lg:px-10"]),
    );
    expect(contentClassNames).not.toContain("max-w-7xl");
  });

  it("test_render_site_header_is_64px_high_when_rendered", () => {
    // Act
    renderSiteHeader("en");

    // Assert: site header v2.0 spec.md §2, a 64px bar.
    const bannerClassNames = Array.from(screen.getByRole("banner").classList);
    expect(bannerClassNames).toContain("h-16");
    expect(bannerClassNames).not.toContain("h-14");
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
