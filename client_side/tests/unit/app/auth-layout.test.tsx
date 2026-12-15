/**
 * Component tests for the auth layout (SCREENS §4, UI_DESIGN §7.4).
 * The layout reads its texts with useTranslations, so the test renders
 * it inside NextIntlClientProvider with the real English message file.
 */
import { render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import AuthLayout from "@/app/(auth)/layout";
import englishMessages from "@/messages/en.json";

// Short name for the English texts of the layout.
const authLayoutTexts = englishMessages.authLayout;

describe("AuthLayout", () => {
  it("test_render_auth_layout_shows_info_points_and_form_column_when_page_opens", () => {
    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <AuthLayout>
          <p>Form column content</p>
        </AuthLayout>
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
});
