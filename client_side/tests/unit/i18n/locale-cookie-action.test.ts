/**
 * Unit tests for the Server Action that saves the UI language in the
 * cookie NEXT_LOCALE (MEMORY D-139).
 * cookies() only works inside the Next.js server, so the tests use a
 * fake cookie store that records every set() call.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { saveLocaleChoiceInCookie } from "@/i18n/locale-cookie-action";

// The fake cookie store. vi.hoisted makes it exist before the vi.mock
// factory runs.
const fakeCookieStore = vi.hoisted(() => ({ set: vi.fn() }));

vi.mock("next/headers", () => ({
  cookies: async () => fakeCookieStore,
}));

// One year in seconds, written out here on purpose, so the test does
// not just repeat the constant from the code.
const oneYearInSeconds = 31_536_000;

describe("saveLocaleChoiceInCookie", () => {
  beforeEach(() => {
    fakeCookieStore.set.mockReset();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("test_save_locale_choice_sets_cookie_with_safe_attributes_when_locale_is_bn", async () => {
    // Act
    await saveLocaleChoiceInCookie("bn");

    // Assert
    expect(fakeCookieStore.set).toHaveBeenCalledTimes(1);
    expect(fakeCookieStore.set).toHaveBeenCalledWith("NEXT_LOCALE", "bn", {
      path: "/",
      maxAge: oneYearInSeconds,
      sameSite: "lax",
      secure: false,
      httpOnly: true,
    });
  });

  it("test_save_locale_choice_sets_secure_cookie_when_running_in_production", async () => {
    // Arrange
    vi.stubEnv("NODE_ENV", "production");

    // Act
    await saveLocaleChoiceInCookie("en");

    // Assert
    expect(fakeCookieStore.set).toHaveBeenCalledWith(
      "NEXT_LOCALE",
      "en",
      expect.objectContaining({ secure: true }),
    );
  });

  it.each<unknown>(["xx", "BN", "", "../x", 123, null, undefined, { locale: "bn" }])(
    "test_save_locale_choice_sets_no_cookie_when_value_is_unsupported_%j",
    async (unsupportedValue) => {
      // Act
      await saveLocaleChoiceInCookie(unsupportedValue);

      // Assert
      expect(fakeCookieStore.set).not.toHaveBeenCalled();
    },
  );
});
