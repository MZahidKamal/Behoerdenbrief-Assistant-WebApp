/**
 * Unit tests for the error text hook (API_DESIGN §3.5, MEMORY D-143).
 * The hook reads its texts with next-intl, so each test renders it
 * inside NextIntlClientProvider with a real message file.
 */
import { renderHook } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";

import type { SupportedLocale } from "@/i18n/locale-settings";
import { ApiError, networkErrorCode } from "@/lib/api/client";
import { useApiErrorText } from "@/lib/api/useApiErrorText";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

/**
 * Run the hook in one UI language and give back its text function.
 *
 * @param locale - The current UI language.
 * @returns The function that finds the text for an error.
 */
function renderApiErrorTextHook(
  locale: SupportedLocale,
): (error: unknown) => string {
  function IntlTestProvider({ children }: { children: ReactNode }) {
    return (
      <NextIntlClientProvider
        locale={locale}
        messages={messagesByLocale[locale]}
      >
        {children}
      </NextIntlClientProvider>
    );
  }

  const { result } = renderHook(() => useApiErrorText(), {
    wrapper: IntlTestProvider,
  });
  return result.current;
}

/**
 * Build an ApiError with the given code, like the API client does.
 *
 * @param code - The error code.
 * @returns An ApiError with test values.
 */
function createApiErrorWithCode(code: string): ApiError {
  return new ApiError({
    status: 400,
    code,
    title: "Test error",
    detail: null,
    instance: null,
    fieldErrors: [],
  });
}

describe("useApiErrorText", () => {
  it("test_get_api_error_text_returns_english_text_when_code_is_known", () => {
    // Arrange
    const getApiErrorText = renderApiErrorTextHook("en");
    const apiError = createApiErrorWithCode("transaction_limit_reached");

    // Act
    const errorText = getApiErrorText(apiError);

    // Assert
    expect(errorText).toBe(englishMessages.errors.transaction_limit_reached);
  });

  it("test_get_api_error_text_returns_bengali_text_when_code_is_known_and_locale_is_bn", () => {
    // Arrange
    const getApiErrorText = renderApiErrorTextHook("bn");
    const apiError = createApiErrorWithCode("transaction_limit_reached");

    // Act
    const errorText = getApiErrorText(apiError);

    // Assert
    expect(errorText).toBe(bengaliMessages.errors.transaction_limit_reached);
  });

  it("test_get_api_error_text_returns_network_text_when_code_is_network_error", () => {
    // Arrange
    const getApiErrorText = renderApiErrorTextHook("en");
    const apiError = createApiErrorWithCode(networkErrorCode);

    // Act
    const errorText = getApiErrorText(apiError);

    // Assert
    expect(errorText).toBe(englishMessages.errors.network_error);
  });

  it.each([
    ["en", englishMessages.errors.fallback],
    ["bn", bengaliMessages.errors.fallback],
  ] as const)(
    "test_get_api_error_text_returns_fallback_when_code_is_unknown_and_locale_is_%s",
    (locale, expectedFallbackText) => {
      // Arrange
      const getApiErrorText = renderApiErrorTextHook(locale);
      const apiError = createApiErrorWithCode("code_without_text");

      // Act
      const errorText = getApiErrorText(apiError);

      // Assert
      expect(errorText).toBe(expectedFallbackText);
    },
  );

  it.each(["constructor", "__proto__", "toString", "hasOwnProperty"])(
    "test_get_api_error_text_returns_fallback_when_code_is_built_in_property_%s",
    (builtInPropertyName) => {
      // Arrange
      const getApiErrorText = renderApiErrorTextHook("en");
      const apiError = createApiErrorWithCode(builtInPropertyName);

      // Act
      const errorText = getApiErrorText(apiError);

      // Assert
      expect(errorText).toBe(englishMessages.errors.fallback);
    },
  );

  it.each([
    ["a plain Error", new Error("Something broke")],
    ["a string", "Something broke"],
    ["undefined", undefined],
  ])(
    "test_get_api_error_text_returns_fallback_when_error_is_%s",
    (_errorDescription, error) => {
      // Arrange
      const getApiErrorText = renderApiErrorTextHook("en");

      // Act
      const errorText = getApiErrorText(error);

      // Assert
      expect(errorText).toBe(englishMessages.errors.fallback);
    },
  );
});
