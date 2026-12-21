/**
 * Component tests for the Logout button (SECURITY §4.2, MEMORY D-234).
 * The button reads its texts with next-intl and logs out with TanStack
 * Query, so each test renders it inside both providers with the real
 * message files. The Supabase auth client and the login status are fakes.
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
  fakeLoginState: { status: "authenticated" as AuthSessionStatus },
  signOutMock: vi.fn(),
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({ signOut: signOutMock }),
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: fakeLoginState.status,
    user: null,
    getAccessToken: async () => undefined,
  }),
}));

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// Short names for the English texts the tests look for.
const logoutTexts = englishMessages.logout;

/**
 * Render the Logout button with the given login status.
 *
 * @param status - The login status.
 * @param locale - The UI language; English by default.
 */
function renderLogoutButton(
  status: AuthSessionStatus,
  locale: SupportedLocale = "en",
) {
  fakeLoginState.status = status;
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={new QueryClient()}>
        <LogoutArea>
          <LogoutButton />
        </LogoutArea>
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

/**
 * Give the button with the given name; a missing button fails the assert.
 *
 * @param buttonName - The accessible name of the button.
 * @returns The button element.
 */
function getButton(buttonName: string): HTMLButtonElement {
  const button = screen.queryByRole("button", { name: buttonName });
  expect(button).not.toBeNull();
  return button as HTMLButtonElement;
}

/** Let the pending promises and the React updates finish. */
async function finishPendingWork(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

beforeEach(() => {
  signOutMock.mockReset();
  signOutMock.mockResolvedValue({ error: null });
  takeDeliberateLogout();
});

describe("LogoutButton", () => {
  it("test_logout_button_is_hidden_when_user_is_not_logged_in", () => {
    // Act
    renderLogoutButton("unauthenticated");

    // Assert
    expect(screen.queryByRole("button")).toBeNull();
  });

  it.each<[SupportedLocale, string]>([
    ["en", "Log out"],
    ["bn", "লগআউট করুন"],
  ])(
    "test_logout_button_is_shown_when_logged_in_and_locale_is_%s",
    (locale, buttonName) => {
      // Act
      renderLogoutButton("authenticated", locale);

      // Assert
      expect(getButton(buttonName).type).toBe("button");
    },
  );

  it.each<[SupportedLocale, string]>([
    ["en", "Log out"],
    ["bn", "লগআউট করুন"],
  ])(
    "test_logout_label_is_screen_reader_text_below_768px_when_locale_is_%s",
    (locale, buttonName) => {
      // Act
      renderLogoutButton("authenticated", locale);

      // Assert: below 768px the label is only hidden to the eye
      // (sr-only), so it stays the button's accessible name; the icon is
      // decoration and the button needs no aria-label (site-header v2.1
      // spec.md §2).
      const button = getButton(buttonName);
      const label = button.querySelector("span");
      expect(label?.textContent).toBe(buttonName);
      expect(label?.className).toBe("max-md:sr-only");
      expect(button.querySelector("svg")?.getAttribute("aria-hidden")).toBe(
        "true",
      );
      expect(button.getAttribute("aria-label")).toBeNull();
    },
  );

  it("test_logout_button_is_32px_ghost_pressed_foreground_10_percent", () => {
    // Act
    renderLogoutButton("authenticated");

    // Assert: site-header v2.1 spec.md §2, a 32px ghost header control
    // (44px on touch) with 13px text, pressed --foreground at 10 %, no
    // border; below 768px a 32px square with only the icon. From 768px
    // the padding is 12px.
    const buttonClassNames = Array.from(
      getButton(logoutTexts.button).classList,
    );
    expect(buttonClassNames).toEqual(
      expect.arrayContaining([
        "min-h-8",
        "pointer-coarse:min-h-11",
        "text-[13px]",
        "active:bg-foreground/10",
        "max-md:size-8",
        "max-md:min-h-8",
        "max-md:pointer-coarse:size-11",
        "md:px-3",
      ]),
    );
    expect(buttonClassNames).not.toContain("max-sm:size-8");
    expect(buttonClassNames).not.toContain("border-border-strong");
  });

  it("test_logout_button_text_is_muted_until_hovered", () => {
    // Act
    renderLogoutButton("authenticated");

    // Assert: site-header v2.1 spec.md §5, Log out at rest is
    // --muted-foreground on --glass, and --foreground on hover.
    const buttonClassNames = Array.from(
      getButton(logoutTexts.button).classList,
    );
    expect(buttonClassNames).toEqual(
      expect.arrayContaining(["text-muted-foreground", "hover:text-foreground"]),
    );
    expect(buttonClassNames).not.toContain("text-foreground");
  });

  it("test_logout_button_signs_out_this_browser_only_when_clicked", async () => {
    // Arrange
    renderLogoutButton("authenticated");

    // Act
    fireEvent.click(getButton(logoutTexts.button));
    await finishPendingWork();

    // Assert
    expect(signOutMock).toHaveBeenCalledTimes(1);
    expect(signOutMock).toHaveBeenCalledWith({ scope: "local" });
  });

  it("test_logout_button_marks_logout_as_deliberate_when_clicked", async () => {
    // Arrange
    renderLogoutButton("authenticated");

    // Act
    fireEvent.click(getButton(logoutTexts.button));
    await finishPendingWork();

    // Assert
    expect(takeDeliberateLogout()).toBe(true);
  });

  it("test_logout_button_shows_error_text_when_sign_out_throws", async () => {
    // Arrange
    signOutMock.mockRejectedValue(new Error("Storage failed"));
    renderLogoutButton("authenticated");

    // Act
    fireEvent.click(getButton(logoutTexts.button));

    // Assert: the text shows, and the mark does not stay.
    await waitFor(() =>
      expect(screen.queryByRole("alert")).not.toBeNull(),
    );
    expect(screen.getByRole("alert").textContent).toBe(logoutTexts.errorText);
    expect(takeDeliberateLogout()).toBe(false);
  });

  it("test_logout_button_shows_no_error_when_sign_out_returns_error", async () => {
    // Arrange: Supabase removed the local session, but the server call
    // failed (no network).
    signOutMock.mockResolvedValue({ error: { message: "Failed to fetch" } });
    renderLogoutButton("authenticated");

    // Act
    fireEvent.click(getButton(logoutTexts.button));
    await finishPendingWork();

    // Assert
    expect(signOutMock).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
