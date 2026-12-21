/**
 * Component tests for the register page `/register` (SCREENS S-04).
 * The page shows the register form, which needs next-intl, TanStack
 * Query and the App Router, so the test renders it inside both providers.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import RegisterPage from "@/app/(auth)/register/page";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";
import englishMessages from "@/messages/en.json";

const { fakeLoginState } = vi.hoisted(() => ({
  fakeLoginState: { status: "unauthenticated" as AuthSessionStatus },
}));

// The form calls useRouter, which needs the App Router; this test only
// checks the render, so a fake router is enough.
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
function renderRegisterPage() {
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={new QueryClient()}>
        <RegisterPage />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

describe("RegisterPage", () => {
  it("test_render_register_page_shows_registration_form_when_page_opens", () => {
    // Act
    renderRegisterPage();

    // Assert: the form and the info column of the frame.
    expect(
      screen.queryByRole("heading", {
        name: englishMessages.registration.title,
      }),
    ).not.toBeNull();
    expect(
      screen.queryByRole("button", {
        name: englishMessages.registration.submit,
      }),
    ).not.toBeNull();
    expect(
      screen.queryByText(englishMessages.authLayout.pointBengaliHelp),
    ).not.toBeNull();
  });

  it("test_register_page_hides_info_column_and_form_when_logged_in", () => {
    // Arrange
    fakeLoginState.status = "authenticated";

    // Act
    renderRegisterPage();

    // Assert: no part of the frame shows before the redirect.
    expect(screen.queryByText(englishMessages.authLayout.pointBengaliHelp)).toBeNull();
    expect(
      screen.queryByRole("heading", {
        name: englishMessages.registration.title,
      }),
    ).toBeNull();
  });
});
