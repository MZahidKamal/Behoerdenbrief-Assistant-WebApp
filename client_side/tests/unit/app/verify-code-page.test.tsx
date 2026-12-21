/**
 * Component tests for the verification code page `/verify-code`
 * (SCREENS S-05). The page shows the code form, which needs next-intl and
 * TanStack Query, so the test renders it inside both providers.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import VerifyCodePage from "@/app/(auth)/verify-code/page";
import englishMessages from "@/messages/en.json";

describe("VerifyCodePage", () => {
  it("test_render_verify_code_page_shows_verification_form", () => {
    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={new QueryClient()}>
          <VerifyCodePage />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert
    expect(
      screen.getByRole("heading", {
        name: englishMessages.verificationCode.title,
      }),
    ).toBeDefined();
    expect(
      screen.getByRole("button", {
        name: englishMessages.verificationCode.submit,
      }),
    ).toBeDefined();
    expect(
      screen.queryByText(englishMessages.authLayout.pointBengaliHelp),
    ).not.toBeNull();
  });
});
