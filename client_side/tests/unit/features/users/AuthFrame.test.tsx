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
});
