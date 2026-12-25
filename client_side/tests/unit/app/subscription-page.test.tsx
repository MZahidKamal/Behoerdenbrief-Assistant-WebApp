/**
 * Component tests for the subscription page `/subscription` (SCREENS S-15;
 * PRD B-02, B-07 to B-09): every state of the plan, the usage and the
 * read-only part, in both UI languages. The API client and the login status
 * are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import SubscriptionPage, { instant } from "@/app/(user)/subscription/page";
import type {
  Subscription,
  SubscriptionOverview,
} from "@/features/billing/subscription-types";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildApiError } from "@/tests/support/api-error";
import {
  buildPaidSubscription,
  buildReadOnlyOverview,
  buildSubscriptionOverview,
  buildUsage,
} from "@/tests/support/subscription-overview";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, fakeAuthSession } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  fakeAuthSession: { status: "authenticated" },
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: fakeAuthSession.status,
    user: null,
    getAccessToken: async () => "invented-access-token",
  }),
}));

const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
type Locale = keyof typeof messagesByLocale;
const locales: Locale[] = ["en", "bn"];

const texts = englishMessages.subscription;
const bengaliDigitPattern = /[০-৯]/;

/** Render the page with its own query client that never retries. */
function renderPage(locale: Locale = "en") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <SubscriptionPage />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return queryClient;
}

/**
 * Let the API answer with an overview, and wait for the plan card.
 *
 * @param subscriptionOverview - The answer.
 * @param locale - The UI language.
 */
async function renderLoadedPage(
  subscriptionOverview: SubscriptionOverview,
  locale: Locale = "en",
): Promise<void> {
  fakeApiClient.requestApi.mockResolvedValue(subscriptionOverview);
  renderPage(locale);
  await screen.findByRole("region", {
    name: messagesByLocale[locale].subscription.planTitle,
  });
}

/** Give the value after a label of the plan card, or null without it. */
function getPlanValue(label: string): string | null {
  const term = screen.queryByText(label, { selector: "dt" });
  return term?.nextElementSibling?.textContent ?? null;
}

beforeEach(() => {
  fakeAuthSession.status = "authenticated";
  fakeApiClient.requestApi.mockReset();
});

describe("the request of the subscription page", () => {
  it("test_subscription_page_sends_one_request_with_the_token", async () => {
    // Act
    await renderLoadedPage(buildSubscriptionOverview());

    // Assert
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith(
      "/api/v1/billing/subscription",
      expect.objectContaining({
        method: "GET",
        accessToken: "invented-access-token",
      }),
    );
  });

  it("test_subscription_query_key_never_holds_the_token", async () => {
    // Arrange
    fakeApiClient.requestApi.mockResolvedValue(buildSubscriptionOverview());

    // Act
    const queryClient = renderPage();
    await screen.findByRole("region", { name: texts.planTitle });

    // Assert
    const queryKeys = queryClient
      .getQueryCache()
      .getAll()
      .map((query) => query.queryKey);
    expect(queryKeys).toEqual([["billing", "subscription"]]);
  });

  it("test_subscription_page_sends_nothing_without_a_login", () => {
    // Arrange
    fakeAuthSession.status = "loading";

    // Act
    renderPage();

    // Assert
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
    expect(screen.queryByText(texts.loadingText)).not.toBeNull();
  });

  it("test_subscription_page_opts_out_of_instant_validation", () => {
    // Assert: the guard waits for the browser session (MEMORY D-237).
    expect(instant).toBe(false);
  });
});

describe("the current plan", () => {
  it.each(locales)(
    "test_plan_card_shows_trial_with_its_end [%s]",
    async (locale) => {
      // Arrange
      const localeTexts = messagesByLocale[locale].subscription;

      // Act
      await renderLoadedPage(buildSubscriptionOverview(), locale);

      // Assert: the day in Berlin, and no price and no payment method.
      expect(getPlanValue(localeTexts.planNameLabel)).toBe("Free Trial");
      expect(getPlanValue(localeTexts.planKindLabel)).toBe(
        localeTexts.planKindTrial,
      );
      expect(getPlanValue(localeTexts.statusLabel)).toBe(localeTexts.statusTrial);
      expect(getPlanValue(localeTexts.trialEndsLabel)).toBe("16.01.2027");
      expect(getPlanValue(localeTexts.priceLabel)).toBeNull();
      expect(getPlanValue(localeTexts.paymentMethodLabel)).toBeNull();
    },
  );

  it.each([
    ["en", "4,99\u00a0€ per month"],
    ["bn", "প্রতি মাসে 4,99\u00a0€"],
  ] as const)(
    "test_plan_card_shows_paid_plan_with_price [%s]",
    async (locale, priceText) => {
      // Arrange
      const localeTexts = messagesByLocale[locale].subscription;

      // Act
      await renderLoadedPage(
        buildSubscriptionOverview({ subscription: buildPaidSubscription() }),
        locale,
      );

      // Assert
      expect(getPlanValue(localeTexts.planKindLabel)).toBe(
        localeTexts.planKindPaid,
      );
      expect(getPlanValue(localeTexts.statusLabel)).toBe(
        localeTexts.statusActive,
      );
      expect(getPlanValue(localeTexts.renewsLabel)).toBe("16.01.2027");
      expect(getPlanValue(localeTexts.priceLabel)).toBe(priceText);
      expect(getPlanValue(localeTexts.paymentMethodLabel)).toBe(
        localeTexts.paymentMethodSepaDebit,
      );
    },
  );

  it("test_plan_card_shows_end_of_canceled_but_active_plan", async () => {
    // Act
    await renderLoadedPage(
      buildSubscriptionOverview({
        subscription: buildPaidSubscription({
          canceled_at: "2026-12-20T10:00:00Z",
        }),
      }),
    );

    // Assert
    expect(getPlanValue(texts.statusLabel)).toBe(texts.statusCanceledActive);
    expect(getPlanValue(texts.planEndsLabel)).toBe("16.01.2027");
    expect(getPlanValue(texts.renewsLabel)).toBeNull();
  });

  it("test_plan_card_survives_unknown_status_and_payment_type", async () => {
    // Act
    await renderLoadedPage(
      buildSubscriptionOverview({
        subscription: buildPaidSubscription({
          subscription_status: "paused" as Subscription["subscription_status"],
          payment_method_type: "crypto" as Subscription["payment_method_type"],
        }),
      }),
    );

    // Assert
    expect(getPlanValue(texts.statusLabel)).toBe(texts.statusUnknown);
    expect(getPlanValue(texts.paymentMethodLabel)).toBe(
      texts.paymentMethodOther,
    );
  });

  it("test_plan_status_has_an_icon_and_a_text", async () => {
    // Act
    await renderLoadedPage(buildSubscriptionOverview());

    // Assert
    const statusBadge = screen.getByText(texts.statusTrial);
    expect(statusBadge.querySelector("svg")).not.toBeNull();
  });
});

describe("the usage of this month", () => {
  it.each([
    ["en", "3 of 10 letters used this month", "Letters left: 7"],
    ["bn", "এই মাসে 10টির মধ্যে 3টি চিঠি ব্যবহার হয়েছে", "বাকি আছে: 7টি চিঠি"],
  ] as const)(
    "test_usage_shows_numbers_bar_and_reset_date [%s]",
    async (locale, usageText, remainingText) => {
      // Act
      await renderLoadedPage(buildSubscriptionOverview(), locale);

      // Assert: the text names the bar, so both say the same.
      const progressBar = screen.getByRole("progressbar", { name: usageText });
      expect(progressBar.getAttribute("aria-valuenow")).toBe("30");
      expect(screen.queryByText(remainingText)).not.toBeNull();
      expect(screen.queryByText(/01\.01\.2027/)).not.toBeNull();
      expect(document.body.textContent).not.toMatch(bengaliDigitPattern);
    },
  );

  it("test_usage_over_the_limit_fills_the_bar_and_leaves_zero", async () => {
    // Act: the user changed to a smaller plan.
    await renderLoadedPage(
      buildSubscriptionOverview({
        usage: buildUsage({
          used_this_month: 12,
          transaction_limit: 5,
          remaining_this_month: 0,
        }),
      }),
    );

    // Assert
    const progressBar = screen.getByRole("progressbar", {
      name: "12 of 5 letters used this month",
    });
    expect(progressBar.getAttribute("aria-valuenow")).toBe("100");
    expect(screen.queryByText("Letters left: 0")).not.toBeNull();
  });

  it.each([
    ["en", "Used: 4 · Left: 1", "Used: 7 · Left: 0"],
    [
      "bn",
      "ব্যবহার হয়েছে: 4টি · বাকি আছে: 1টি",
      "ব্যবহার হয়েছে: 7টি · বাকি আছে: 0টি",
    ],
  ] as const)(
    "test_usage_per_authority_shows_each_authority [%s]",
    async (locale, firstUsageText, secondUsageText) => {
      // Arrange
      const usage = buildUsage({
        limit_scope: "per_authority",
        transaction_limit: 5,
        used_this_month: 11,
        remaining_this_month: null,
        per_authority: [
          {
            authority_id: "11111111-1111-4111-8111-111111111111",
            display_name: "Jobcenter Frankfurt am Main",
            used_this_month: 4,
            remaining_this_month: 1,
          },
          {
            authority_id: "22222222-2222-4222-8222-222222222222",
            display_name: "Techniker Krankenkasse (TK)",
            used_this_month: 7,
            remaining_this_month: 0,
          },
        ],
      });

      // Act
      await renderLoadedPage(buildSubscriptionOverview({ usage }), locale);

      // Assert: no bar, because there is no limit for all letters.
      const authorityList = screen.getByRole("list", {
        name: messagesByLocale[locale].subscription.authorityListLabel,
      });
      const listTexts = within(authorityList)
        .getAllByRole("listitem")
        .map((item) => item.textContent);
      expect(listTexts).toEqual([
        `Jobcenter Frankfurt am Main${firstUsageText}`,
        `Techniker Krankenkasse (TK)${secondUsageText}`,
      ]);
      expect(screen.queryByRole("progressbar")).toBeNull();
    },
  );

  it("test_usage_per_authority_shows_text_without_letters", async () => {
    // Act
    await renderLoadedPage(
      buildSubscriptionOverview({
        usage: buildUsage({
          limit_scope: "per_authority",
          used_this_month: 0,
          remaining_this_month: null,
          per_authority: [],
        }),
      }),
    );

    // Assert
    expect(screen.queryByText(texts.noAuthorityUsageText)).not.toBeNull();
    expect(screen.queryByRole("list")).toBeNull();
  });
});

describe("the read-only part", () => {
  it.each(locales)(
    "test_read_only_part_tells_of_failed_payment [%s]",
    async (locale) => {
      // Arrange
      const localeTexts = messagesByLocale[locale].subscription;
      const pastDueSubscription = buildPaidSubscription({
        subscription_status: "past_due",
      });

      // Act
      await renderLoadedPage(buildReadOnlyOverview(pastDueSubscription), locale);

      // Assert: the cause, no date, and no usage.
      expect(
        screen.queryByText(localeTexts.readOnlyPaymentFailedText),
      ).not.toBeNull();
      expect(getPlanValue(localeTexts.statusLabel)).toBe(
        localeTexts.statusPastDue,
      );
      expect(screen.queryByText(/16\.01\.2027/)).toBeNull();
      expect(
        screen.queryByRole("region", { name: localeTexts.usageTitle }),
      ).toBeNull();
    },
  );

  it.each(locales)(
    "test_read_only_part_never_says_a_trial_ended_without_plan [%s]",
    async (locale) => {
      // Arrange: a reactivated account never had a trial.
      const localeTexts = messagesByLocale[locale].subscription;
      const trialWord = locale === "en" ? /trial/i : /ট্রায়াল/;

      // Act
      await renderLoadedPage(buildReadOnlyOverview(), locale);

      // Assert
      expect(
        screen.queryByText(localeTexts.readOnlyNoSubscriptionText),
      ).not.toBeNull();
      expect(screen.queryByText(localeTexts.noPlanText)).not.toBeNull();
      expect(document.body.textContent).not.toMatch(trialWord);
    },
  );

  it("test_read_only_part_lists_what_works_and_what_not", async () => {
    // Act
    await renderLoadedPage(buildReadOnlyOverview());

    // Assert
    const readOnlyPart = screen.getByRole("region", {
      name: texts.readOnlyTitle,
    });
    const listTexts = within(readOnlyPart)
      .getAllByRole("list")
      .map((list) =>
        within(list)
          .getAllByRole("listitem")
          .map((item) => item.textContent),
      );
    expect(listTexts).toEqual([
      [
        texts.readOnlyAllowedView,
        texts.readOnlyAllowedPdf,
        texts.readOnlyAllowedDrafts,
        texts.readOnlyAllowedDeadlines,
        texts.readOnlyAllowedSettings,
      ],
      [
        texts.readOnlyBlockedLetters,
        texts.readOnlyBlockedPreview,
        texts.readOnlyBlockedChat,
        texts.readOnlyBlockedReplies,
      ],
    ]);
  });

  it("test_read_only_part_is_missing_for_a_normal_account", async () => {
    // Act
    await renderLoadedPage(buildSubscriptionOverview());

    // Assert
    expect(screen.queryByText(texts.readOnlyTitle)).toBeNull();
  });
});

describe("the error of the subscription page", () => {
  it("test_subscription_retry_keeps_button_busy_then_focuses_title", async () => {
    // Arrange: the first request fails, the second one waits.
    fakeApiClient.requestApi.mockRejectedValueOnce(
      buildApiError(503, "service_unavailable"),
    );
    renderPage();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(texts.loadErrorTitle);
    const openAnswer = Promise.withResolvers<SubscriptionOverview>();
    fakeApiClient.requestApi.mockReturnValueOnce(openAnswer.promise);
    const retryButton = screen.getByRole("button", { name: texts.retryButton });
    retryButton.focus();

    // Act: the button stays while the request runs.
    fireEvent.click(retryButton);
    await waitFor(() => {
      expect(retryButton.getAttribute("aria-busy")).toBe("true");
    });
    expect(document.activeElement).toBe(retryButton);
    openAnswer.resolve(buildSubscriptionOverview());

    // Assert
    await waitFor(() => {
      expect(screen.queryByRole("alert")).toBeNull();
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { level: 1 }),
      );
    });
    expect(screen.queryByRole("region", { name: texts.planTitle })).not.toBeNull();
  });

  it("test_subscription_page_shows_no_error_for_ended_session", async () => {
    // Arrange: ExpiredSessionHandler leads to the login page.
    fakeApiClient.requestApi.mockRejectedValue(
      buildApiError(401, "session_expired"),
    );

    // Act
    const queryClient = renderPage();
    await waitFor(() => {
      expect(
        queryClient.getQueryState(["billing", "subscription"])?.status,
      ).toBe("error");
    });

    // Assert
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText(texts.loadingText)).not.toBeNull();
  });
});
