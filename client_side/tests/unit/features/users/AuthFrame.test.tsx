/**
 * Component tests for the auth frame (SCREENS §4, UI_DESIGN §7.4).
 * The frame reads its texts with useTranslations, so the test renders
 * it inside NextIntlClientProvider with the real English message file.
 */
import { render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import { AuthFrame } from "@/features/users/components/AuthFrame";
import englishMessages from "@/messages/en.json";

// Short name for the English texts of the frame.
const authLayoutTexts = englishMessages.authLayout;

/**
 * Render the frame around a short page content, in English.
 *
 * @returns The render container.
 */
function renderAuthFrame(): HTMLElement {
  const { container } = render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <AuthFrame>
        <p>Form column content</p>
      </AuthFrame>
    </NextIntlClientProvider>,
  );
  return container;
}

/**
 * Give the first element that matches the selector; it fails on its own
 * assert when there is none.
 *
 * @param container - The render container.
 * @param selector - The CSS selector.
 * @returns The element.
 */
function getElement(container: HTMLElement, selector: string): HTMLElement {
  const element = container.querySelector(selector);
  expect(element).not.toBeNull();
  return element as HTMLElement;
}

describe("AuthFrame", () => {
  it("test_auth_frame_shows_info_points_and_form_column_with_page", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: the tagline is one text, also with its accent part.
    expect(getElement(container, "[data-slot='auth-tagline']").textContent).toBe(
      authLayoutTexts.tagline,
    );
    for (const infoPointText of [
      authLayoutTexts.pointBengaliHelp,
      authLayoutTexts.pointPrivacy,
      authLayoutTexts.pointEuData,
    ]) {
      expect(screen.getByText(infoPointText)).toBeDefined();
    }
    expect(screen.getByText("Form column content")).toBeDefined();
    const legalNavigation = screen.getByRole("navigation", {
      name: authLayoutTexts.footerNavigationLabel,
    });
    const legalLinks = within(legalNavigation).getAllByRole("link");
    expect(legalLinks.map((legalLink) => legalLink.getAttribute("href"))).toEqual([
      "/legal/impressum",
      "/legal/datenschutz",
      "/legal/agb",
    ]);
  });

  it("test_auth_frame_shows_points_as_ordered_list_numbered_01_to_03", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: the numbers replace the check icons (S-03 spec.md §3.1).
    const pointItems = getElement(container, "ol").querySelectorAll("li");
    expect(
      Array.from(pointItems).map((pointItem) => pointItem.textContent),
    ).toEqual([
      `01${authLayoutTexts.pointBengaliHelp}`,
      `02${authLayoutTexts.pointPrivacy}`,
      `03${authLayoutTexts.pointEuData}`,
    ]);
  });

  it("test_auth_frame_shows_tagline_and_points_outside_the_glass_card", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: the page sits in the glass card; the tagline and the points
    // are the column next to it (S-03 v2.1 spec.md §2).
    const cardElement = getElement(container, "[data-slot='card']");
    expect(cardElement.getAttribute("data-variant")).toBe("glass");
    expect(cardElement.contains(screen.getByText("Form column content"))).toBe(
      true,
    );
    const introElement = getElement(container, "[data-slot='auth-intro']");
    expect(cardElement.contains(introElement)).toBe(false);
    expect(
      introElement.contains(getElement(container, "[data-slot='auth-points']")),
    ).toBe(true);
  });

  it("test_auth_frame_wraps_tagline_text_after_last_comma_in_em", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: "in Bengali." is the accent part (spec.md §2).
    const accentElements = getElement(
      container,
      "[data-slot='auth-tagline']",
    ).querySelectorAll("em");
    expect(accentElements).toHaveLength(1);
    expect(accentElements[0].textContent).toBe("in Bengali.");
    expect(Array.from(accentElements[0].classList)).toContain("accent-word");
  });

  it("test_auth_frame_orbit_rings_are_hidden_from_screen_readers", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: five decorative rings, from 768px only (spec.md §2).
    const orbitRingsElement = getElement(container, "[data-slot='orbit-rings']");
    expect(orbitRingsElement.getAttribute("aria-hidden")).toBe("true");
    expect(orbitRingsElement.querySelectorAll("circle")).toHaveLength(5);
    expect(Array.from(orbitRingsElement.classList)).toEqual(
      expect.arrayContaining(["hidden", "md:block"]),
    );
  });

  it("test_auth_frame_points_use_11px_mono_numbers_and_body_texts", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: numbers 11px Geist Mono in --accent-text, texts in
    // --muted-foreground (design.html), one wrapping row below 1024px.
    const pointsElement = getElement(container, "[data-slot='auth-points']");
    expect(Array.from(pointsElement.classList)).toEqual(
      expect.arrayContaining(["text-body", "max-lg:flex", "max-lg:flex-wrap"]),
    );
    const pointItems = pointsElement.querySelectorAll("li");
    expect(pointItems.length).toBe(3);
    for (const pointItem of Array.from(pointItems)) {
      const [numberPart, textPart] = Array.from(pointItem.children);
      expect(Array.from(numberPart.classList)).toEqual(
        expect.arrayContaining(["font-mono", "text-[11px]", "text-accent-text"]),
      );
      expect(Array.from(textPart.classList)).toContain("text-muted-foreground");
    }
  });

  it("test_auth_frame_legal_links_are_german_caption_links", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: 12px German links after the card, 44px on touch screens.
    const cardElement = getElement(container, "[data-slot='card']");
    const legalNavigation = screen.getByRole("navigation", {
      name: authLayoutTexts.footerNavigationLabel,
    });
    expect(cardElement.contains(legalNavigation)).toBe(false);
    expect(
      cardElement.compareDocumentPosition(legalNavigation) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      Array.from(getElement(container, "nav ul").classList),
    ).toContain("text-caption");
    const legalLinks = within(legalNavigation).getAllByRole("link");
    expect(legalLinks).toHaveLength(3);
    for (const legalLink of legalLinks) {
      expect(legalLink.getAttribute("lang")).toBe("de");
      expect(Array.from(legalLink.classList)).toEqual(
        expect.arrayContaining(["tap-target", "text-subtle-foreground"]),
      );
    }
  });
});
