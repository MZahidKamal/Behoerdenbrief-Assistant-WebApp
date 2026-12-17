/**
 * Component tests for the home page `/dashboard` (SCREENS S-09). The page
 * reads its title with useTranslations, so the test renders it inside
 * NextIntlClientProvider with the real English messages.
 */
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import DashboardPage, { instant } from "@/app/(user)/dashboard/page";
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

  it("test_dashboard_page_opts_out_of_instant_validation", () => {
    // Assert: the guard waits for the browser session, so the page
    // cannot be instant (MEMORY D-237).
    expect(instant).toBe(false);
  });

  it("test_render_dashboard_page_shows_link_to_profile", () => {
    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <DashboardPage />
      </NextIntlClientProvider>,
    );

    // Assert: a plain link until the user navigation exists (MEMORY K-67).
    const profileLink = screen.queryByRole("link", {
      name: englishMessages.dashboard.profileLink,
    });
    expect(profileLink).not.toBeNull();
    expect((profileLink as HTMLElement).getAttribute("href")).toBe("/profile");
  });
});
