/**
 * Component tests for the login page `/login` (SCREENS S-03). The page
 * shows the login form, which needs next-intl, TanStack Query and the
 * App Router, so the test renders it inside both providers with a fake
 * router.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import LoginPage from "@/app/(auth)/login/page";
import englishMessages from "@/messages/en.json";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));

// The page also holds LoggedInUserRedirect, which reads the login status.
vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "unauthenticated",
    user: null,
    getAccessToken: async () => undefined,
  }),
}));

describe("LoginPage", () => {
  it("test_render_login_page_shows_login_form", () => {
    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={new QueryClient()}>
          <LoginPage />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert
    expect(
      screen.queryByRole("heading", { name: englishMessages.login.title }),
    ).not.toBeNull();
    expect(
      screen.queryByRole("button", { name: englishMessages.login.submit }),
    ).not.toBeNull();
  });
});
