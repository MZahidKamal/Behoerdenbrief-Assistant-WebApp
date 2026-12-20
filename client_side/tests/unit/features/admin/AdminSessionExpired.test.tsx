/**
 * Component tests for the answer to `403 admin_session_expired` (SCREENS
 * S-16; SECURITY §4.2). The sign-out is a fake, so no Supabase call is
 * made; ExpiredSessionHandler, which leads to the login page, has its own
 * tests.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AdminSessionExpired } from "@/features/admin/components/AdminSessionExpired";
import englishMessages from "@/messages/en.json";

// The mock is created before vi.mock runs, so the factory can use it.
const fakeAdminSessionEnd = vi.hoisted(() => ({
  signOutForNewAdminLogin: vi.fn(),
}));

vi.mock("@/features/admin/admin-session-end", () => fakeAdminSessionEnd);

// Short names for the English texts the tests look for.
const adminRouteGuardTexts = englishMessages.adminRouteGuard;

/**
 * Render the component and give its button.
 *
 * @returns The "Log in again" button.
 */
function renderAdminSessionExpired(): HTMLButtonElement {
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <AdminSessionExpired />
    </NextIntlClientProvider>,
  );
  return screen.getByRole<HTMLButtonElement>("button", {
    name: adminRouteGuardTexts.logInAgainButton,
  });
}

beforeEach(() => {
  fakeAdminSessionEnd.signOutForNewAdminLogin.mockReset();
});

describe("AdminSessionExpired", () => {
  it("test_render_admin_session_expired_signs_out_on_button_click", async () => {
    // Arrange: the sign-out never ends, as while the page goes away.
    fakeAdminSessionEnd.signOutForNewAdminLogin.mockReturnValue(
      new Promise(() => {}),
    );
    const logInAgainButton = renderAdminSessionExpired();

    // Act
    fireEvent.click(logInAgainButton);

    // Assert: one sign-out, and the button shows that it works.
    await waitFor(() => {
      expect(logInAgainButton.getAttribute("aria-busy")).toBe("true");
    });
    expect(
      fakeAdminSessionEnd.signOutForNewAdminLogin,
    ).toHaveBeenCalledExactlyOnceWith();
    expect(screen.getByRole("alert").textContent).toContain(
      adminRouteGuardTexts.sessionExpiredText,
    );
  });

  it("test_render_admin_session_expired_enables_button_after_failure", async () => {
    // Arrange: the first sign-out fails, for example blocked storage.
    fakeAdminSessionEnd.signOutForNewAdminLogin
      .mockRejectedValueOnce(new Error("Invented storage failure"))
      .mockReturnValue(new Promise(() => {}));
    const logInAgainButton = renderAdminSessionExpired();
    fireEvent.click(logInAgainButton);
    await waitFor(() => {
      expect(logInAgainButton.getAttribute("aria-busy")).toBeNull();
    });

    // Act: the admin presses the button again.
    fireEvent.click(logInAgainButton);

    // Assert
    await waitFor(() => {
      expect(fakeAdminSessionEnd.signOutForNewAdminLogin).toHaveBeenCalledTimes(2);
    });
  });
});
