/**
 * Component tests for the banner of a read-only account (PRD B-09; SCREENS
 * §2.2), inside the real layout of the user pages with its real guard. The
 * API client, the App Router and the login status are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import UserLayout from "@/app/(user)/layout";
import type { OwnAccount } from "@/features/users/login-redirect";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, fakeNavigation } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  fakeNavigation: { pathname: "/dashboard", router: { replace: vi.fn() } },
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("next/navigation", () => ({
  usePathname: () => fakeNavigation.pathname,
  useRouter: () => fakeNavigation.router,
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: null,
    getAccessToken: async () => "invented-access-token",
  }),
}));

const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
type Locale = keyof typeof messagesByLocale;

const readOnlyAccount: OwnAccount = { ...buildOwnAccount(), is_read_only: true };

/**
 * Open a user page and wait until the guard shows it.
 *
 * @param pathname - The path of the page.
 * @param ownAccount - The answer of `GET /me`.
 * @param locale - The UI language.
 */
async function openUserPage(
  pathname: string,
  ownAccount: OwnAccount,
  locale: Locale = "en",
): Promise<void> {
  fakeNavigation.pathname = pathname;
  fakeApiClient.requestApi.mockResolvedValue(ownAccount);
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={new QueryClient()}>
        <UserLayout>
          <p>User page</p>
        </UserLayout>
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  await screen.findByText("User page");
}

/** Give the banner, or null without it. */
const queryBanner = (locale: Locale = "en") =>
  screen.queryByRole("region", {
    name: messagesByLocale[locale].readOnlyBanner.regionLabel,
  });

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  fakeNavigation.router.replace.mockReset();
  // jsdom has none, and the navigation of the layout measures itself with it.
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe(): void {}
      disconnect(): void {}
    },
  );
});

describe("ReadOnlyBanner", () => {
  it.each(["en", "bn"] as const)(
    "test_read_only_banner_shows_text_and_link [%s]",
    async (locale) => {
      // Arrange
      const texts = messagesByLocale[locale].readOnlyBanner;

      // Act
      await openUserPage("/dashboard", readOnlyAccount, locale);

      // Assert
      expect(queryBanner(locale)?.textContent).toBe(
        `${texts.title}${texts.text} ${texts.subscriptionLink}`,
      );
      const subscriptionLink = screen.getByRole("link", {
        name: texts.subscriptionLink,
      });
      expect(subscriptionLink.getAttribute("href")).toBe("/subscription");
    },
  );

  it("test_read_only_banner_is_no_alert_and_no_live_region", async () => {
    // Act
    await openUserPage("/profile", readOnlyAccount);

    // Assert: it is not read out again on every page.
    expect(queryBanner()).not.toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("test_read_only_banner_is_missing_for_a_normal_account", async () => {
    // Act
    await openUserPage("/dashboard", buildOwnAccount());

    // Assert
    expect(queryBanner()).toBeNull();
  });

  it("test_read_only_banner_is_missing_on_subscription_page", async () => {
    // Act
    await openUserPage("/subscription", readOnlyAccount);

    // Assert
    expect(queryBanner()).toBeNull();
  });

  it("test_read_only_banner_is_missing_on_profile_completion", async () => {
    // Act: a new account is read-only, because its trial has not started.
    await openUserPage("/complete-profile", {
      ...readOnlyAccount,
      account_status: "verified",
      is_profile_complete: false,
    });

    // Assert
    expect(queryBanner()).toBeNull();
  });

  it("test_read_only_banner_sends_no_second_account_request", async () => {
    // Act
    await openUserPage("/dashboard", readOnlyAccount);
    await new Promise((resolve) => setTimeout(resolve, 10));

    // Assert
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
  });
});
