/**
 * Component tests for the login page `/login` (SCREENS S-03). The page
 * shows the login form, which needs next-intl, TanStack Query and the
 * App Router, so the test renders it inside both providers with a fake
 * router.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import LoginPage from "@/app/(auth)/login/page";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";
import englishMessages from "@/messages/en.json";

const { fakeLoginState } = vi.hoisted(() => ({
  fakeLoginState: { status: "unauthenticated" as AuthSessionStatus },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));

// The page also holds LoggedInUserRedirect, which reads the login status.
vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: fakeLoginState.status,
    user: null,
    getAccessToken: async () => undefined,
  }),
}));

beforeEach(() => {
  fakeLoginState.status = "unauthenticated";
});

// Renders the page inside both providers.
function renderLoginPage() {
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={new QueryClient()}>
        <LoginPage />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

describe("LoginPage", () => {
  it("test_render_login_page_shows_login_form", () => {
    // Act
    renderLoginPage();

    // Assert: the form and the info column of the frame.
    expect(
      screen.queryByRole("heading", { name: englishMessages.login.title }),
    ).not.toBeNull();
    expect(
      screen.queryByRole("button", { name: englishMessages.login.submit }),
    ).not.toBeNull();
    expect(
      screen.queryByText(englishMessages.authLayout.pointBengaliHelp),
    ).not.toBeNull();
  });

  it("test_login_page_hides_info_column_and_form_when_logged_in", () => {
    // Arrange
    fakeLoginState.status = "authenticated";

    // Act
    renderLoginPage();

    // Assert: no part of the frame shows before the redirect.
    expect(screen.queryByText(englishMessages.authLayout.pointBengaliHelp)).toBeNull();
    expect(
      screen.queryByRole("heading", { name: englishMessages.login.title }),
    ).toBeNull();
  });
});
