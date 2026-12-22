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

  it("test_render_dashboard_page_hides_icons_of_profile_card", () => {
    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <DashboardPage />
      </NextIntlClientProvider>,
    );

    // Assert: the person icon and the arrow are decoration.
    const icons = Array.from(
      screen.getByRole("link").querySelectorAll("svg"),
    );
    expect(
      icons.map((icon) => icon.closest('[aria-hidden="true"]') !== null),
    ).toEqual([true, true]);
  });

  it("test_render_dashboard_page_shows_whole_title_as_accent_word", () => {
    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <DashboardPage />
      </NextIntlClientProvider>,
    );

    // Assert: a title of one word is the accent word (S-09 v2.2 spec.md §2).
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.querySelector("em")?.textContent).toBe(
      englishMessages.dashboard.title,
    );
  });
});
