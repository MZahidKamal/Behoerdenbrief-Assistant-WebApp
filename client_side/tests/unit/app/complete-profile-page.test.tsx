/**
 * Component tests for the profile completion page `/complete-profile`
 * (SCREENS S-08). The page shows the profile completion form, which reads
 * its texts with next-intl and the account with TanStack Query, so the
 * test renders it inside both providers with the real English messages.
 * The API client and the login status are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import CompleteProfilePage, {
  instant,
} from "@/app/(user)/complete-profile/page";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import englishMessages from "@/messages/en.json";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mocked request; `GET /me` gives the verified account.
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

describe("CompleteProfilePage", () => {
  it("test_render_complete_profile_page_shows_form", () => {
    // Arrange: the account is in the cache, as under UserRouteGuard.
    const verifiedAccount = buildOwnAccount("verified", false);
    fakeApiClient.requestApi.mockResolvedValue(verifiedAccount);
    const queryClient = new QueryClient();
    queryClient.setQueryData(ownAccountQueryKey, verifiedAccount);

    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={queryClient}>
          <CompleteProfilePage />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert
    const heading = screen.queryByRole("heading", { level: 1 });
    expect(heading).not.toBeNull();
    expect((heading as HTMLElement).textContent).toBe(
      englishMessages.completeProfile.title,
    );
    expect(
      screen.queryByRole("button", {
        name: englishMessages.completeProfile.submit,
      }),
    ).not.toBeNull();
  });

  it("test_complete_profile_page_opts_out_of_instant_validation", () => {
    // Assert: the guard waits for the browser session, so the page
    // cannot be instant (MEMORY D-237).
    expect(instant).toBe(false);
  });
});
