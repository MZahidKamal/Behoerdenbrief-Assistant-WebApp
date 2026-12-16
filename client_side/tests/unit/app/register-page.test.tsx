/**
 * Component tests for the register page `/register` (SCREENS S-04).
 * The page shows the register form, which needs next-intl, TanStack
 * Query and the App Router, so the test renders it inside both providers.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import RegisterPage from "@/app/(auth)/register/page";
import englishMessages from "@/messages/en.json";

// The form calls useRouter, which needs the App Router; this test only
// checks the render, so a fake router is enough.
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

// The page also holds LoggedInUserRedirect, which reads the login status.
vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "unauthenticated",
    user: null,
    getAccessToken: async () => undefined,
  }),
}));

describe("RegisterPage", () => {
  it("test_render_register_page_shows_registration_form_when_page_opens", () => {
    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={new QueryClient()}>
          <RegisterPage />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert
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
  });
});
