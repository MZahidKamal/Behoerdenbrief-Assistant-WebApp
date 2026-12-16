/**
 * Component tests for the password reset page `/reset-password` (SCREENS
 * S-06). The page shows the reset steps, which need next-intl and
 * TanStack Query, so the test renders it inside both providers. Without
 * a reset link in the URL, the request form shows and nothing is checked.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import ResetPasswordPage from "@/app/(auth)/reset-password/page";
import englishMessages from "@/messages/en.json";

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "unauthenticated",
    user: null,
    getAccessToken: async () => undefined,
  }),
}));

describe("ResetPasswordPage", () => {
  it("test_render_reset_password_page_shows_request_form", () => {
    // Arrange: no reset link in the URL.
    window.history.replaceState(null, "", "/reset-password");

    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={new QueryClient()}>
          <ResetPasswordPage />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert
    expect(
      screen.queryByRole("heading", {
        name: englishMessages.passwordReset.title,
      }),
    ).not.toBeNull();
    expect(
      screen.queryByRole("button", {
        name: englishMessages.passwordReset.requestSubmit,
      }),
    ).not.toBeNull();
  });
});
