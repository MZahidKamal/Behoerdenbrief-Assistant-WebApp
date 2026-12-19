/**
 * Component tests for the admin page `/admin/authorities` (SCREENS S-17).
 * The page reads its title with useTranslations, so the test renders it
 * inside NextIntlClientProvider with the real English messages.
 */
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import AdminAuthoritiesPage, { instant } from "@/app/admin/authorities/page";
import englishMessages from "@/messages/en.json";

describe("AdminAuthoritiesPage", () => {
  it("test_render_admin_authorities_page_shows_title", () => {
    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <AdminAuthoritiesPage />
      </NextIntlClientProvider>,
    );

    // Assert
    const heading = screen.queryByRole("heading", { level: 1 });
    expect(heading).not.toBeNull();
    expect((heading as HTMLElement).textContent).toBe(
      englishMessages.adminAuthorities.title,
    );
  });

  it("test_admin_authorities_page_opts_out_of_instant_validation", () => {
    // Assert: the guards wait for the account and the admin access, so the
    // page cannot be instant (MEMORY D-237, D-293).
    expect(instant).toBe(false);
  });
});
