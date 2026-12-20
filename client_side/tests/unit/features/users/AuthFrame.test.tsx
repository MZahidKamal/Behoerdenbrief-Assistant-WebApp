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
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <AuthFrame>
          <p>Form column content</p>
        </AuthFrame>
      </NextIntlClientProvider>,
    );

    // Assert
    expect(screen.getByText(authLayoutTexts.tagline)).toBeDefined();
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

  it("test_auth_frame_shows_tagline_and_points_inside_midnight_panel", () => {
    // Act
    const container = renderAuthFrame();

    // Assert
    const panelElement = getElement(container, "[data-slot='midnight-panel']");
    expect(panelElement.textContent).toContain(authLayoutTexts.tagline);
    expect(panelElement.querySelector("ol")).not.toBeNull();
  });

  it("test_auth_frame_puts_legal_links_after_the_card", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: the page is inside the card, the legal links follow it.
    const cardElement = getElement(container, "[data-slot='card']");
    const legalNavigation = screen.getByRole("navigation", {
      name: authLayoutTexts.footerNavigationLabel,
    });
    expect(cardElement.contains(screen.getByText("Form column content"))).toBe(
      true,
    );
    expect(cardElement.contains(legalNavigation)).toBe(false);
    expect(cardElement.nextElementSibling).toBe(legalNavigation);
  });

  it("test_auth_frame_card_is_400_760_and_800px_wide_by_breakpoint", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: card 400 / 760 / 800px, panel 320 / 360px (spec.md §3.1).
    const cardElement = getElement(container, "[data-slot='card']");
    expect(cardElement.getAttribute("data-variant")).toBe("floating");
    expect(Array.from(cardElement.classList)).toEqual(
      expect.arrayContaining([
        "max-w-100",
        "lg:max-w-190",
        "xl:max-w-200",
        "lg:flex-row",
      ]),
    );
    const panelElement = getElement(container, "[data-slot='midnight-panel']");
    expect(Array.from(panelElement.classList)).toEqual(
      expect.arrayContaining(["lg:w-80", "xl:w-90"]),
    );
  });

  it("test_auth_frame_point_texts_use_small_text_below_1024px", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: numbers and texts stay at 14px (DESIGN_HANDOFF §4).
    const pointParts = getElement(container, "ol").querySelectorAll(
      "li > span",
    );
    expect(pointParts.length).toBe(6);
    for (const pointPart of Array.from(pointParts)) {
      expect(Array.from(pointPart.classList)).toContain("text-small");
    }
  });

  it("test_auth_frame_points_use_v2_1_text_tokens", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: the retired --glow and --midnight-* uses take their v2.1
    // replacements (spec.md §5.6): numbers in --accent-text, texts in
    // --muted-foreground and from 1024px in --foreground.
    const pointItems = getElement(container, "ol").querySelectorAll("li");
    expect(pointItems.length).toBe(3);
    for (const pointItem of Array.from(pointItems)) {
      const [numberPart, textPart] = Array.from(pointItem.children);
      expect(Array.from(numberPart.classList)).toContain("text-accent-text");
      expect(Array.from(textPart.classList)).toEqual(
        expect.arrayContaining(["text-muted-foreground", "lg:text-foreground"]),
      );
    }
  });

  it("test_render_auth_frame_texts_use_medium_weight_not_semibold", () => {
    // Act
    const container = renderAuthFrame();

    // Assert: the tagline and the point numbers use weight 500, not 600,
    // so Bengali keeps its shapes (the developer's decision).
    expect(container.querySelectorAll(".font-semibold")).toHaveLength(0);
    const pointNumbers = getElement(container, "ol").querySelectorAll(
      "li > span:first-child",
    );
    expect(pointNumbers.length).toBe(3);
    for (const pointNumber of Array.from(pointNumbers)) {
      expect(Array.from(pointNumber.classList)).toContain("font-medium");
    }
  });
});
