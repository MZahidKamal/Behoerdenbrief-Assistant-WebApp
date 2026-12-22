/**
 * Component tests for the site footer (site-footer v1.0 spec.md, TASKS
 * T-454): the texts in both UI languages, the legal links, the still logo
 * mark, and the year of the browser clock in Berlin, without a hydration
 * warning.
 */
import { act, render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { hydrateRoot, type Root } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SiteFooter } from "@/components/ui/SiteFooter";
import type { SupportedLocale } from "@/i18n/locale-settings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// 00:00 on 1 January 2027 in Berlin, still 31 December 2026 in UTC.
const newYearInBerlin = new Date("2026-12-31T23:00:00Z");

/**
 * Build the footer with the messages of a UI language.
 *
 * @param locale - The UI language.
 * @param serverYear - The year that the server rendered.
 * @returns The footer inside its provider.
 */
function buildFooter(locale: SupportedLocale, serverYear: string) {
  return (
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <SiteFooter serverYear={serverYear} />
    </NextIntlClientProvider>
  );
}

/**
 * Give the copyright line.
 *
 * @param container - The element that holds the footer.
 * @returns The element of the line.
 */
function getCopyrightLine(container: ParentNode): HTMLElement {
  const copyrightLine = container.querySelector<HTMLElement>(
    "[data-slot='site-footer-copyright']",
  );
  expect(copyrightLine).not.toBeNull();
  return copyrightLine as HTMLElement;
}

describe("SiteFooter", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-22T12:00:00Z") });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it.each([
    ["en", "© 2026 Behördenbrief Assistant. All rights reserved."],
    ["bn", "© 2026 Behördenbrief Assistant. সর্বস্বত্ব সংরক্ষিত।"],
  ] as const)("test_site_footer_shows_copyright_line_in_%s", (locale, lineText) => {
    // Act
    const { container } = render(buildFooter(locale, "2026"));

    // Assert: Western digits, no thousands separator, one text; the app
    // name is German in both languages (spec.md §5).
    const copyrightLine = getCopyrightLine(container);
    expect(copyrightLine.textContent).toBe(lineText);
    expect(copyrightLine.querySelector("[lang='de']")?.textContent).toBe(
      "Behördenbrief Assistant",
    );
  });

  it.each(["en", "bn"] as const)(
    "test_site_footer_has_three_german_legal_links_in_order_in_%s",
    (locale) => {
      // Act
      render(buildFooter(locale, "2026"));

      // Assert: the same targets and the same tab as before (spec.md §4).
      const legalNavigation = within(
        screen.getByRole("contentinfo"),
      ).getByRole("navigation", {
        name: locale === "en" ? "Legal pages" : "আইনি পাতা",
      });
      const legalLinks = within(legalNavigation).getAllByRole("link");
      expect(
        legalLinks.map((legalLink) => ({
          text: legalLink.textContent,
          target: legalLink.getAttribute("href"),
          language: legalLink.getAttribute("lang"),
          opensIn: legalLink.getAttribute("target"),
        })),
      ).toEqual([
        {
          text: "Impressum",
          target: "/legal/impressum",
          language: "de",
          opensIn: null,
        },
        {
          text: "Datenschutz",
          target: "/legal/datenschutz",
          language: "de",
          opensIn: null,
        },
        { text: "AGB", target: "/legal/agb", language: "de", opensIn: null },
      ]);
    },
  );

  it("test_site_footer_logo_is_still_decorative_and_20px", () => {
    // Act
    const { container } = render(buildFooter("en", "2026"));

    // Assert: one copy without any motion (spec.md §3).
    const logoMarks = container.querySelectorAll("svg");
    expect(logoMarks).toHaveLength(1);
    expect(logoMarks[0].getAttribute("aria-hidden")).toBe("true");
    expect(logoMarks[0].getAttribute("width")).toBe("20");
    expect(
      logoMarks[0].querySelectorAll("animate, animateTransform"),
    ).toHaveLength(0);
  });

  it("test_site_footer_shows_new_year_of_browser_clock_in_berlin", () => {
    // Arrange: the server rendered one second before the turn of the year.
    vi.setSystemTime(newYearInBerlin);

    // Act
    const { container } = render(buildFooter("bn", "2026"));

    // Assert
    expect(getCopyrightLine(container).textContent).toContain("© 2027 ");
  });

  it("test_site_footer_hydrates_without_warning_when_the_year_turns", async () => {
    // Arrange: the server HTML of the old year; then the year turns.
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    const onRecoverableError = vi.fn();
    const container = document.createElement("div");
    container.innerHTML = renderToString(buildFooter("en", "2026"));
    document.body.append(container);
    expect(getCopyrightLine(container).textContent).toContain("© 2026 ");
    vi.setSystemTime(newYearInBerlin);

    // Act
    let root: Root | undefined;
    await act(async () => {
      root = hydrateRoot(container, buildFooter("en", "2026"), {
        onRecoverableError,
      });
    });

    // Assert
    expect(getCopyrightLine(container).textContent).toContain("© 2027 ");
    expect(onRecoverableError).not.toHaveBeenCalled();
    expect(consoleError).not.toHaveBeenCalled();
    act(() => root?.unmount());
    container.remove();
  });
});
