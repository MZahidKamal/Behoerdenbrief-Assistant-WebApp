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
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import ProfilePage, { instant } from "@/app/(user)/profile/page";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import englishMessages from "@/messages/en.json";
import { dataExportsPath } from "@/tests/support/data-export";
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

/** Answer `GET /me` with this account and the data exports with none. */
function answerWithAccount(account: OwnAccount): void {
  fakeApiClient.requestApi.mockImplementation(async (path: string) =>
    path === dataExportsPath ? { items: [] } : account,
  );
}

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_POLL_INTERVAL_MS", "1000");
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("ProfilePage", () => {
  it("test_render_profile_page_shows_profile_title", () => {
    // Arrange: the account is in the cache, as under UserRouteGuard.
    const activeAccount = buildOwnAccountWithAddress();
    answerWithAccount(activeAccount);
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

  it("test_profile_page_head_shows_initials_name_and_email", () => {
    // Arrange
    const activeAccount = buildOwnAccountWithAddress();
    answerWithAccount(activeAccount);
    const queryClient = new QueryClient();
    queryClient.setQueryData(ownAccountQueryKey, activeAccount);

    // Act
    const { container } = render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={queryClient}>
          <ProfilePage />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert: the avatar is decoration, the name and the email are text.
    const pageHead = container.querySelector("[data-slot='page-head']");
    expect(pageHead).not.toBeNull();
    const avatar = pageHead?.querySelector("[data-slot='initials-avatar']");
    expect(avatar?.textContent).toBe("RU");
    expect(avatar?.getAttribute("aria-hidden")).toBe("true");
    expect(
      Array.from(pageHead?.querySelectorAll("p") ?? [], (line) => line.textContent),
    ).toEqual(["Rahim Uddin", "rahim@example.com"]);
  });

  it("test_profile_page_shows_no_head_while_account_is_unknown", () => {
    // Arrange: `GET /me` never answers.
    fakeApiClient.requestApi.mockReturnValue(new Promise(() => {}));

    // Act
    const { container } = render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={new QueryClient()}>
          <ProfilePage />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert
    expect(container.querySelector("[data-slot='page-head']")).toBeNull();
    expect(screen.queryByRole("heading")).toBeNull();
  });

  it("test_profile_page_opts_out_of_instant_validation", () => {
    // Assert: the guard waits for the browser session, so the page
    // cannot be instant (MEMORY D-237).
    expect(instant).toBe(false);
  });
});
