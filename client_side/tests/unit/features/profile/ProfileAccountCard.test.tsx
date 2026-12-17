/**
 * Component tests for the account card of the profile page (SCREENS S-13;
 * PRD A-05). The card reads its texts with next-intl and the account with
 * TanStack Query; the API client and the login status are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ProfileAccountCard } from "@/features/profile/components/ProfileAccountCard";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import englishMessages from "@/messages/en.json";
import { buildOwnAccountWithAddress } from "@/tests/support/own-account";

// The mocks are created before vi.mock runs, so the factories can use them.
const fakeApiClient = vi.hoisted(() => ({ requestApi: vi.fn() }));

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

// Short names for the English texts the tests look for.
const profileTexts = englishMessages.profile;

/**
 * Render the card, with the account in the cache or none.
 *
 * @param cachedAccount - The account in the cache, or null for none.
 * @returns The rendered container.
 */
function renderProfileAccountCard(cachedAccount: OwnAccount | null) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  if (cachedAccount !== null) {
    queryClient.setQueryData(ownAccountQueryKey, cachedAccount);
  }
  return render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <ProfileAccountCard />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  ).container;
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
});

describe("ProfileAccountCard", () => {
  it("test_profile_account_card_shows_customer_number_and_email", () => {
    // Act
    renderProfileAccountCard(buildOwnAccountWithAddress());

    // Assert
    const heading = screen.queryByRole("heading", { level: 2 });
    expect((heading as HTMLElement).textContent).toBe(profileTexts.accountTitle);
    expect(screen.queryByText(profileTexts.customerNumberLabel)).not.toBeNull();
    expect(screen.queryByText("C-000123")).not.toBeNull();
    expect(screen.queryByText(profileTexts.customerNumberHint)).not.toBeNull();
    expect(screen.queryByText(profileTexts.emailLabel)).not.toBeNull();
    expect(screen.queryByText("rahim@example.com")).not.toBeNull();
    expect(screen.queryByText(profileTexts.emailHint)).not.toBeNull();
  });

  it("test_profile_account_card_shows_nothing_while_account_is_unknown", () => {
    // Arrange: `GET /me` never answers.
    fakeApiClient.requestApi.mockImplementation(
      () => new Promise<OwnAccount>(() => {}),
    );

    // Act
    const container = renderProfileAccountCard(null);

    // Assert
    expect(container.innerHTML).toBe("");
  });
});
