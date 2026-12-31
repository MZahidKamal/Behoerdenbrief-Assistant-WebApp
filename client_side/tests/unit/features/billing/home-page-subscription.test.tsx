/**
 * Component tests for the usage card and the message after the profile
 * completion on the home page (SCREENS S-08, S-09; MEMORY K-66, D-327). The
 * API client and the login status are fakes; the save runs through the real
 * hook of the profile form.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { Activity, StrictMode, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import DashboardPage from "@/app/(user)/dashboard/page";
import type { SubscriptionOverview } from "@/features/billing/subscription-types";
import { useChangeOwnAccount } from "@/features/profile/hooks/useChangeOwnAccount";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildApiError } from "@/tests/support/api-error";
import { buildOwnAccount } from "@/tests/support/own-account";
import {
  buildReadOnlyOverview,
  buildSubscriptionOverview,
} from "@/tests/support/subscription-overview";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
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
const cardTexts = englishMessages.subscription;
const messageTexts = englishMessages.profileCompletedMessage;

const completeAccount = buildOwnAccount();
const incompleteAccount: OwnAccount = {
  ...completeAccount,
  account_status: "verified",
  is_profile_complete: false,
};

// What the fake API answers for the subscription.
let subscriptionAnswer: SubscriptionOverview | Error;
let queryClient: QueryClient;

/** Put the query client and the messages around an element. */
function withProviders(children: ReactNode, locale: Locale = "en") {
  return (
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    </NextIntlClientProvider>
  );
}

/**
 * Save the own account with the hook of the profile form.
 *
 * @param accountBefore - The account in the cache before the save.
 */
async function saveAddress(accountBefore: OwnAccount): Promise<void> {
  queryClient.setQueryData(ownAccountQueryKey, accountBefore);
  const { result } = renderHook(() => useChangeOwnAccount(), {
    wrapper: ({ children }) => withProviders(children),
  });
  await act(async () => {
    await result.current.mutateAsync({ city: "Frankfurt am Main" });
  });
}

/** Wait until the card shows its numbers. */
async function waitForUsage(): Promise<void> {
  await screen.findByRole("progressbar");
}

beforeEach(() => {
  subscriptionAnswer = buildSubscriptionOverview();
  queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(async (path: string) => {
    if (path === "/api/v1/me") {
      return completeAccount;
    }
    // Without a case, the home page has no case lookup.
    if (path === "/api/v1/cases") {
      return { items: [] };
    }
    if (subscriptionAnswer instanceof Error) {
      throw subscriptionAnswer;
    }
    return subscriptionAnswer;
  });
});

describe("the usage card", () => {
  it.each([
    ["en", "3 of 10 letters used this month", "Starts again on 01.01.2027"],
    [
      "bn",
      "এই মাসে 10টির মধ্যে 3টি চিঠি ব্যবহার হয়েছে",
      "আবার শুরু হবে 01.01.2027 তারিখে",
    ],
  ] as const)(
    "test_usage_card_shows_numbers_date_and_link [%s]",
    async (locale, usageText, resetText) => {
      // Act
      render(withProviders(<DashboardPage />, locale));
      await waitForUsage();

      // Assert
      expect(screen.queryByText(usageText)).not.toBeNull();
      expect(screen.queryByText(resetText)).not.toBeNull();
      const subscriptionLink = screen.getByRole("link", {
        name: messagesByLocale[locale].subscription.subscriptionLink,
      });
      expect(subscriptionLink.getAttribute("href")).toBe("/subscription");
    },
  );

  it("test_usage_card_shows_only_link_for_read_only_account", async () => {
    // Arrange
    subscriptionAnswer = buildReadOnlyOverview();

    // Act
    render(withProviders(<DashboardPage />));
    await waitFor(() => {
      expect(screen.queryByText(cardTexts.loadingText)).toBeNull();
    });

    // Assert
    const usageCard = screen.getByRole("region", { name: cardTexts.title });
    expect(usageCard.textContent).toBe(
      `${cardTexts.title}${cardTexts.subscriptionLink}`,
    );
  });

  it("test_usage_card_error_keeps_the_rest_of_the_page", async () => {
    // Arrange
    subscriptionAnswer = buildApiError(503, "service_unavailable");

    // Act
    render(withProviders(<DashboardPage />));

    // Assert
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(cardTexts.loadErrorTitle);
    expect(screen.queryByRole("button", { name: cardTexts.retryButton })).not.toBeNull();
    const linkTargets = screen
      .getAllByRole("link")
      .map((link) => link.getAttribute("href"));
    expect(linkTargets).toEqual(["/profile", "/notifications", "/subscription"]);
  });
});

describe("the message after the profile completion", () => {
  /** Give the text of the message, or undefined while there is none. */
  const queryMessageText = () =>
    screen
      .queryAllByRole("status")
      .find((region) => region.querySelector('[data-slot="alert"]') !== null)
      ?.textContent;

  it.each([
    ["en", "Your free trial has started.It ends on 16.01.2027."],
    ["bn", "আপনার ফ্রি ট্রায়াল শুরু হয়েছে।এটি শেষ হবে 16.01.2027 তারিখে।"],
  ] as const)(
    "test_message_tells_of_the_started_trial [%s]",
    async (locale, messageText) => {
      // Arrange
      await saveAddress(incompleteAccount);

      // Act
      render(withProviders(<DashboardPage />, locale));

      // Assert
      await waitFor(() => {
        expect(queryMessageText()).toBe(messageText);
      });
    },
  );

  it("test_message_tells_of_no_plan_with_a_link", async () => {
    // Arrange
    subscriptionAnswer = buildReadOnlyOverview();
    await saveAddress(incompleteAccount);

    // Act
    render(withProviders(<DashboardPage />));

    // Assert
    await waitFor(() => {
      expect(queryMessageText()).toBe(
        `${messageTexts.profileCompleteTitle}${messageTexts.noPlanText} ${messageTexts.subscriptionLink}`,
      );
    });
  });

  it("test_message_tells_only_of_the_profile_after_an_error", async () => {
    // Arrange
    subscriptionAnswer = buildApiError(503, "service_unavailable");
    await saveAddress(incompleteAccount);

    // Act
    render(withProviders(<DashboardPage />));

    // Assert
    await waitFor(() => {
      expect(queryMessageText()).toBe(messageTexts.profileCompleteTitle);
    });
  });

  it("test_message_region_is_empty_first_and_takes_no_focus", async () => {
    // Arrange
    await saveAddress(incompleteAccount);

    // Act
    render(withProviders(<DashboardPage />));

    // Assert: a screen reader reads the text that comes in later.
    const emptyRegions = screen
      .getAllByRole("status")
      .filter((region) => region.textContent === "");
    expect(emptyRegions).toHaveLength(1);
    await waitFor(() => {
      expect(queryMessageText()).toBeDefined();
    });
    expect(emptyRegions[0].textContent).toBe(queryMessageText());
    expect(document.activeElement).toBe(document.body);
  });

  it("test_message_keeps_its_text_after_a_reload_of_the_plan", async () => {
    // Arrange
    await saveAddress(incompleteAccount);
    render(withProviders(<DashboardPage />));
    await waitFor(() => {
      expect(queryMessageText()).toContain(messageTexts.trialStartedTitle);
    });

    // Act
    subscriptionAnswer = buildReadOnlyOverview();
    await act(() => queryClient.invalidateQueries());
    await waitFor(() => {
      expect(screen.queryByRole("progressbar")).toBeNull();
    });

    // Assert: a screen reader hears the message once.
    expect(queryMessageText()).toContain(messageTexts.trialStartedTitle);
  });

  it("test_message_shows_in_strict_mode", async () => {
    // Arrange: React runs each effect twice there.
    await saveAddress(incompleteAccount);

    // Act
    render(<StrictMode>{withProviders(<DashboardPage />)}</StrictMode>);
    await waitForUsage();
    await act(() => new Promise<void>((resolve) => setTimeout(resolve, 10)));

    // Assert
    expect(queryMessageText()).toContain(messageTexts.trialStartedTitle);
  });

  it("test_message_does_not_come_back_on_the_next_visit", async () => {
    // Arrange
    await saveAddress(incompleteAccount);
    const { unmount } = render(withProviders(<DashboardPage />));
    await waitFor(() => {
      expect(queryMessageText()).toBeDefined();
    });

    // Act
    unmount();
    render(withProviders(<DashboardPage />));
    await waitForUsage();

    // Assert
    expect(queryMessageText()).toBeUndefined();
  });

  it("test_message_does_not_come_back_on_a_kept_page", async () => {
    // Arrange: Next.js keeps a page that the user left in an Activity.
    await saveAddress(incompleteAccount);
    const buildPage = (mode: "visible" | "hidden") =>
      withProviders(
        <Activity mode={mode}>
          <DashboardPage />
        </Activity>,
      );
    const { rerender } = render(buildPage("visible"));
    await waitFor(() => {
      expect(queryMessageText()).toBeDefined();
    });

    // Act
    rerender(buildPage("hidden"));
    await act(() => new Promise<void>((resolve) => setTimeout(resolve, 10)));
    rerender(buildPage("visible"));
    await waitForUsage();

    // Assert
    expect(queryMessageText()).toBeUndefined();
  });

  it("test_message_is_missing_after_a_change_of_a_complete_profile", async () => {
    // Arrange: a save on the profile page.
    await saveAddress(completeAccount);

    // Act
    render(withProviders(<DashboardPage />));
    await waitForUsage();

    // Assert
    expect(queryMessageText()).toBeUndefined();
  });

  it("test_message_is_missing_after_logout_and_for_another_user", async () => {
    // Arrange: a logout empties the cache, and another user logs in.
    await saveAddress(incompleteAccount);
    queryClient.clear();
    queryClient.setQueryData(ownAccountQueryKey, {
      ...completeAccount,
      id: "99999999-9999-4999-8999-999999999999",
    });

    // Act
    render(withProviders(<DashboardPage />));
    await waitForUsage();

    // Assert
    expect(queryMessageText()).toBeUndefined();
  });

  it("test_message_is_missing_when_the_mark_is_of_another_account", async () => {
    // Arrange: the account changed, but the mark is still there.
    await saveAddress(incompleteAccount);
    queryClient.setQueryData(ownAccountQueryKey, {
      ...completeAccount,
      id: "99999999-9999-4999-8999-999999999999",
    });

    // Act
    render(withProviders(<DashboardPage />));
    await waitForUsage();

    // Assert
    expect(queryMessageText()).toBeUndefined();
  });
});
