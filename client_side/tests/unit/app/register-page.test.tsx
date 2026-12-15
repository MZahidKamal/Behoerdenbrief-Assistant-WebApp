/**
 * Component tests for the register page `/register` (SCREENS S-04).
 * The page shows the register form, which needs next-intl and TanStack
 * Query, so the test renders it inside both providers.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import RegisterPage from "@/app/(auth)/register/page";
import englishMessages from "@/messages/en.json";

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
      screen.getByRole("heading", {
        name: englishMessages.registration.title,
      }),
    ).toBeDefined();
    expect(
      screen.getByRole("button", { name: englishMessages.registration.submit }),
    ).toBeDefined();
  });
});
