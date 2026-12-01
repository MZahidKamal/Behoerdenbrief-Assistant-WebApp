/**
 * Unit tests for the next-intl request configuration: which UI language
 * a request gets and which message file it loads.
 * next-intl/server only works inside the Next.js server, so the tests
 * use a fake getRequestConfig. Like the real one, it returns the given
 * function unchanged.
 */
import { describe, expect, it, vi } from "vitest";

import requestConfig from "@/i18n/request";
import type { SupportedLocale } from "@/i18n/locale-settings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

// The cookie value that the fake cookies() gives back. vi.hoisted makes
// it exist before the vi.mock factories run.
const fakeCookieStore = vi.hoisted(() => ({
  cookieValue: undefined as string | undefined,
}));

// The fake cookie store knows only the cookie "NEXT_LOCALE", so the tests
// also check that request.ts reads the right cookie name.
vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (cookieName: string) =>
      cookieName === "NEXT_LOCALE" && fakeCookieStore.cookieValue !== undefined
        ? { value: fakeCookieStore.cookieValue }
        : undefined,
  }),
}));

vi.mock("next-intl/server", () => ({
  getRequestConfig: (createRequestConfig: unknown) => createRequestConfig,
}));

/**
 * Run the request configuration with a cookie value and an optional
 * language that server code asks for.
 *
 * @param cookieValue - The value of the language cookie, or undefined.
 * @param requestedLocale - A language asked for on purpose, or undefined.
 * @returns The language and the messages for the request.
 */
async function loadRequestConfig(
  cookieValue: string | undefined,
  requestedLocale?: SupportedLocale,
) {
  fakeCookieStore.cookieValue = cookieValue;
  return requestConfig({
    locale: requestedLocale,
    requestLocale: Promise.resolve(undefined),
  });
}

describe("requestConfig", () => {
  it("test_load_request_config_uses_english_when_cookie_is_missing", async () => {
    // Act
    const loadedConfig = await loadRequestConfig(undefined);

    // Assert
    expect(loadedConfig.locale).toBe("en");
    expect(loadedConfig.messages).toBe(englishMessages);
  });

  it("test_load_request_config_uses_bengali_when_cookie_is_bn", async () => {
    // Act
    const loadedConfig = await loadRequestConfig("bn");

    // Assert
    expect(loadedConfig.locale).toBe("bn");
    expect(loadedConfig.messages).toBe(bengaliMessages);
  });

  it("test_load_request_config_uses_english_when_cookie_is_en", async () => {
    // Act
    const loadedConfig = await loadRequestConfig("en");

    // Assert
    expect(loadedConfig.locale).toBe("en");
    expect(loadedConfig.messages).toBe(englishMessages);
  });

  it.each(["xx", "BN", "", "../../etc/passwd"])(
    "test_load_request_config_uses_english_when_cookie_is_unsupported_%j",
    async (unsupportedCookieValue) => {
      // Act
      const loadedConfig = await loadRequestConfig(unsupportedCookieValue);

      // Assert
      expect(loadedConfig.locale).toBe("en");
      expect(loadedConfig.messages).toBe(englishMessages);
    },
  );

  it("test_load_request_config_uses_requested_locale_when_server_code_asks_for_it", async () => {
    // Act
    const loadedConfig = await loadRequestConfig("en", "bn");

    // Assert
    expect(loadedConfig.locale).toBe("bn");
    expect(loadedConfig.messages).toBe(bengaliMessages);
  });
});
