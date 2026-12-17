/**
 * Component tests for the profile completion page `/complete-profile`
 * (SCREENS S-08). The page reads its title with useTranslations, so the
 * test renders it inside NextIntlClientProvider with the real English
 * messages.
 */
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import CompleteProfilePage, {
  instant,
} from "@/app/(user)/complete-profile/page";
import englishMessages from "@/messages/en.json";

describe("CompleteProfilePage", () => {
  it("test_render_complete_profile_page_shows_title", () => {
    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <CompleteProfilePage />
      </NextIntlClientProvider>,
    );

    // Assert
    const heading = screen.queryByRole("heading", { level: 1 });
    expect(heading).not.toBeNull();
    expect((heading as HTMLElement).textContent).toBe(
      englishMessages.completeProfile.title,
    );
  });

  it("test_complete_profile_page_opts_out_of_instant_validation", () => {
    // Assert: the guard waits for the browser session, so the page
    // cannot be instant (MEMORY D-237).
    expect(instant).toBe(false);
  });
});
