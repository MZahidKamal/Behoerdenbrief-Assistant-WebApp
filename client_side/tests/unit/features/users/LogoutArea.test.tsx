/**
 * Component tests for LogoutArea, the logout state of the site header
 * (SECURITY §4.2, MEMORY D-234, site header spec.md §3.1). Each test
 * renders a header with the real Logout button inside the area, with the
 * real message files and TanStack Query. The Supabase auth client and the
 * login status are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LogoutArea } from "@/features/users/components/LogoutArea";
import { LogoutButton } from "@/features/users/components/LogoutButton";
import type { SupportedLocale } from "@/i18n/locale-settings";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";
import { takeDeliberateLogout } from "@/lib/session-end";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeLoginState, signOutMock } = vi.hoisted(() => ({
  fakeLoginState: {
    status: "authenticated" as AuthSessionStatus,
    hasLogoutFailed: false,
  },
  signOutMock: vi.fn(),
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({ signOut: signOutMock }),
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    ...fakeLoginState,
    user: null,
    getAccessToken: async () => undefined,
  }),
}));

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

/**
 * Build a header with the Logout button inside LogoutArea. A new element
 * on each call, so a rerender really renders again.
 *
 * @param queryClient - The query client; the same one for a rerender.
 * @param locale - The UI language; English by default.
 * @returns The element to render.
 */
function buildLogoutArea(
  queryClient: QueryClient,
  locale: SupportedLocale = "en",
) {
  return (
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <LogoutArea>
          <header>
            <LogoutButton />
          </header>
        </LogoutArea>
      </QueryClientProvider>
    </NextIntlClientProvider>
  );
}

/** Let the pending promises and the React updates finish. */
async function finishPendingWork(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

/**
 * Give the error alert after it showed; a missing alert fails the assert.
 *
 * @returns The alert element.
 */
async function waitForAlert(): Promise<HTMLElement> {
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeNull());
  return screen.getByRole("alert");
}

beforeEach(() => {
  fakeLoginState.status = "authenticated";
  fakeLoginState.hasLogoutFailed = false;
  signOutMock.mockReset();
  signOutMock.mockRejectedValue(new Error("Storage failed"));
  takeDeliberateLogout();
});

describe("LogoutArea", () => {
  it.each<SupportedLocale>(["en", "bn"])(
    "test_logout_area_shows_alert_under_header_when_logout_throws_%s",
    async (locale) => {
      // Arrange
      render(buildLogoutArea(new QueryClient(), locale));

      // Act
      fireEvent.click(screen.getByRole("button"));

      // Assert: the alert comes after the header, not inside it, and is
      // announced with role="alert" as before.
      const alertElement = await waitForAlert();
      const bannerElement = screen.getByRole("banner");
      const alertPosition = bannerElement.compareDocumentPosition(alertElement);
      expect(alertPosition & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(0);
      expect(bannerElement.contains(alertElement)).toBe(false);
      expect(alertElement.getAttribute("role")).toBe("alert");
      expect(alertElement.textContent).toBe(
        messagesByLocale[locale].logout.errorText,
      );
    },
  );

  it("test_logout_area_error_text_is_the_alert_title", async () => {
    // Arrange
    render(buildLogoutArea(new QueryClient()));

    // Act
    fireEvent.click(screen.getByRole("button"));

    // Assert: design.html, the logout error is an error alert with a title
    // only (the developer's look decision), the circle-alert icon and the
    // padding of every alert.
    const alertElement = await waitForAlert();
    const alertClassNames = Array.from(alertElement.classList);
    expect(alertElement.querySelector(".lucide-circle-alert")).not.toBeNull();
    expect(
      alertElement.querySelector("[data-slot='alert-title']")?.textContent,
    ).toBe(messagesByLocale.en.logout.errorText);
    expect(alertElement.querySelector("[data-slot='alert-description']")).toBeNull();
    expect(alertClassNames).not.toContain("px-3");
    expect(alertClassNames).not.toContain("py-2");
  });

  it("test_logout_area_shows_no_alert_when_logout_did_not_fail", async () => {
    // Arrange
    signOutMock.mockResolvedValue({ error: null });
    render(buildLogoutArea(new QueryClient()));

    // Act
    fireEvent.click(screen.getByRole("button"));
    await finishPendingWork();

    // Assert
    expect(signOutMock).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("test_logout_area_clears_error_when_user_is_logged_out", async () => {
    // Arrange: the logout failed and the alert shows.
    const queryClient = new QueryClient();
    const { rerender } = render(buildLogoutArea(queryClient));
    fireEvent.click(screen.getByRole("button"));
    await waitForAlert();

    // Act: the user is logged out, then logged in again.
    fakeLoginState.status = "unauthenticated";
    rerender(buildLogoutArea(queryClient));
    await finishPendingWork();
    const alertWhileLoggedOut = screen.queryByRole("alert");
    fakeLoginState.status = "authenticated";
    rerender(buildLogoutArea(queryClient));
    await finishPendingWork();

    // Assert: the old error does not come back.
    expect(alertWhileLoggedOut).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("test_logout_area_shows_alert_of_a_logout_that_the_app_started", () => {
    // For example after a 401: nobody clicked the button.
    fakeLoginState.hasLogoutFailed = true;

    render(buildLogoutArea(new QueryClient()));

    expect(screen.queryByRole("alert")?.textContent).toBe(
      englishMessages.logout.errorText,
    );
  });

  it("test_clicked_button_stays_busy_with_the_focus_while_logging_out", async () => {
    // Arrange: the logout waits for the network.
    signOutMock.mockReturnValue(new Promise(() => undefined));
    const queryClient = new QueryClient();
    const { rerender } = render(buildLogoutArea(queryClient));
    const button = screen.getByRole("button");
    button.focus();
    fireEvent.click(button);
    await finishPendingWork();

    // Act
    fakeLoginState.status = "logging_out";
    rerender(buildLogoutArea(queryClient));
    await finishPendingWork();

    // Assert
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect(document.activeElement).toBe(button);
  });

  it("test_button_is_hidden_during_a_logout_that_the_app_started", () => {
    fakeLoginState.status = "logging_out";

    render(buildLogoutArea(new QueryClient()));

    expect(screen.queryByRole("button")).toBeNull();
  });

  it("test_use_log_out_mutation_throws_when_used_outside_logout_area", () => {
    // Arrange: React logs the thrown error; keep the test output clean.
    const consoleErrorSpy = vi
      .spyOn(console, "error")
      .mockImplementation(() => undefined);

    // Act and Assert
    expect(() =>
      render(
        <NextIntlClientProvider locale="en" messages={englishMessages}>
          <LogoutButton />
        </NextIntlClientProvider>,
      ),
    ).toThrow("useLogOutMutation needs a LogoutArea around it.");
    consoleErrorSpy.mockRestore();
  });
});
