/**
 * Component tests for the start page placeholder.
 * The root layout owns the main element, so the page must not add one.
 */
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import HomePage from "@/app/page";
import englishMessages from "@/messages/en.json";

// The page holds LoggedInUserRedirect, which needs the App Router and the
// login status; this test only checks the render, so fakes are enough.
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "loading",
    user: null,
    getAccessToken: async () => undefined,
  }),
}));

describe("HomePage", () => {
  it("test_render_home_page_shows_section_without_main_when_page_opens", () => {
    // Act
    const { container } = render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <HomePage />
      </NextIntlClientProvider>,
    );

    // Assert
    expect(container.querySelector("section")).not.toBeNull();
    expect(screen.queryByRole("main")).toBeNull();
  });

  it("test_home_page_shows_section_without_status_text_while_loading", () => {
    // Act: the mocked login status is `loading`, as after a refresh.
    const { container } = render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <HomePage />
      </NextIntlClientProvider>,
    );

    // Assert: the home page shows no "Checking your login …" text.
    expect(container.querySelector("section")).not.toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });
});
