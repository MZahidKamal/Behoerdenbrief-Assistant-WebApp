/**
 * Component tests for the home page `/dashboard` (SCREENS S-09). The page
 * reads its title with useTranslations, so the test renders it inside
 * NextIntlClientProvider with the real English messages.
 */
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import DashboardPage from "@/app/(user)/dashboard/page";
import englishMessages from "@/messages/en.json";

describe("DashboardPage", () => {
  it("test_render_dashboard_page_shows_home_title", () => {
    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <DashboardPage />
      </NextIntlClientProvider>,
    );

    // Assert
    const heading = screen.queryByRole("heading", { level: 1 });
    expect(heading).not.toBeNull();
    expect((heading as HTMLElement).textContent).toBe(
      englishMessages.dashboard.title,
    );
  });
});
