/**
 * Component tests for the profile page `/profile` (SCREENS S-13). The page
 * shows the account card and the personal data card, which read their
 * texts with next-intl and the account with TanStack Query, so the test
 * renders it inside both providers with the real English messages. The
 * API client and the login status are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import ProfilePage, { instant } from "@/app/(user)/profile/page";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import englishMessages from "@/messages/en.json";
import { buildOwnAccountWithAddress } from "@/tests/support/own-account";

// The mocked request; `GET /me` gives the active account.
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

describe("ProfilePage", () => {
  it("test_render_profile_page_shows_profile_title", () => {
    // Arrange: the account is in the cache, as under UserRouteGuard.
    const activeAccount = buildOwnAccountWithAddress();
    fakeApiClient.requestApi.mockResolvedValue(activeAccount);
    const queryClient = new QueryClient();
    queryClient.setQueryData(ownAccountQueryKey, activeAccount);

    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={queryClient}>
          <ProfilePage />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert
    const heading = screen.queryByRole("heading", { level: 1 });
    expect(heading).not.toBeNull();
    expect((heading as HTMLElement).textContent).toBe(
      englishMessages.profile.title,
    );
    expect(
      screen.queryByText(englishMessages.profile.accountTitle),
    ).not.toBeNull();
    expect(
      screen.queryByText(englishMessages.profile.personalDataTitle),
    ).not.toBeNull();
  });

  it("test_profile_page_opts_out_of_instant_validation", () => {
    // Assert: the guard waits for the browser session, so the page
    // cannot be instant (MEMORY D-237).
    expect(instant).toBe(false);
  });
});
