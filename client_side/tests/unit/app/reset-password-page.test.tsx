/**
 * Component tests for the password reset page `/reset-password` (SCREENS
 * S-06). The page shows the reset steps, which need next-intl and
 * TanStack Query, so the test renders it inside both providers. Without
 * a reset link in the URL, the request form shows and nothing is checked.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ResetPasswordPage from "@/app/(auth)/reset-password/page";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";
import englishMessages from "@/messages/en.json";

const { fakeLoginState } = vi.hoisted(() => ({
  fakeLoginState: { status: "unauthenticated" as AuthSessionStatus },
}));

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

  it("test_reset_password_page_shows_frame_with_recovery_session", () => {
    // Arrange: the reset link logs the user in with a recovery session.
    window.history.replaceState(null, "", "/reset-password");
    fakeLoginState.status = "authenticated";

    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={new QueryClient()}>
          <ResetPasswordPage />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert: the page is not hidden like /login; frame and steps show.
    expect(
      screen.queryByText(englishMessages.authLayout.pointBengaliHelp),
    ).not.toBeNull();
    expect(
      screen.queryByRole("heading", {
        name: englishMessages.passwordReset.title,
      }),
    ).not.toBeNull();
  });
});
