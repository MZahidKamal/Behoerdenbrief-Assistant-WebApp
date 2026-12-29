/**
 * Tests for the profile page under the real UserRouteGuard (SCREENS S-13,
 * §1.1; MEMORY D-237, D-240): an active account sees both cards, and a
 * save updates the read view from the answer, with no new `GET /me`. The
 * API client, the App Router and the login status are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import ProfilePage from "@/app/(user)/profile/page";
import { UserRouteGuard } from "@/features/users/components/UserRouteGuard";
import type { OwnAccount } from "@/features/users/login-redirect";
import englishMessages from "@/messages/en.json";
import { dataExportsPath } from "@/tests/support/data-export";
import { buildOwnAccountWithAddress } from "@/tests/support/own-account";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, fakeRouter } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  fakeRouter: { replace: vi.fn(), push: vi.fn() },
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/profile",
  useRouter: () => fakeRouter,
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

// The saved account, and the answer of a save that changed the city.
const savedAccount = buildOwnAccountWithAddress();
const changedAccount: OwnAccount = {
  ...savedAccount,
  address: {
    address_line: "Musterstraße 1",
    postal_code: "60311",
    city: "Offenbach am Main",
  },
};

/**
 * Give the number of calls of `/me` with one HTTP method so far.
 *
 * @param method - The HTTP method, for example `GET`.
 * @returns The number of calls.
 */
function countRequests(method: string): number {
  return (
    fakeApiClient.requestApi.mock.calls as Array<[string, { method: string }]>
  ).filter(
    ([path, requestOptions]) =>
      path === "/api/v1/me" && requestOptions.method === method,
  ).length;
}

/** Render the guard around the page, as `app/(user)/layout.tsx` does. */
function renderGuardedProfilePage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <UserRouteGuard>
          <ProfilePage />
        </UserRouteGuard>
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  fakeRouter.replace.mockReset();
  fakeRouter.push.mockReset();
  vi.stubEnv("NEXT_PUBLIC_POLL_INTERVAL_MS", "1000");
  // `GET /me` gives the saved account; `PATCH /me` the changed one. There is
  // no data export.
  fakeApiClient.requestApi.mockImplementation(
    async (path: string, requestOptions: { method: string }) => {
      if (path === dataExportsPath) {
        return { items: [] };
      }
      return requestOptions.method === "PATCH" ? changedAccount : savedAccount;
    },
  );
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("Profile page under UserRouteGuard", () => {
  it("test_profile_page_flow_shows_all_cards_for_an_active_account", async () => {
    // Act
    renderGuardedProfilePage();

    // Assert
    expect(await screen.findByText("C-000123")).not.toBeNull();
    const headings = screen.getAllByRole("heading");
    expect(headings.map((heading) => heading.textContent)).toEqual([
      profileTexts.title,
      profileTexts.accountTitle,
      profileTexts.personalDataTitle,
      profileTexts.securityTitle,
      profileTexts.twoFactorTitle,
      englishMessages.dataExport.title,
    ]);
    expect(fakeRouter.replace).not.toHaveBeenCalled();
  });

  it("test_profile_page_flow_save_updates_read_view_without_new_get", async () => {
    // Arrange
    renderGuardedProfilePage();
    fireEvent.click(
      await screen.findByRole("button", { name: profileTexts.editButton }),
    );
    fireEvent.change(
      screen.getByLabelText(englishMessages.completeProfile.cityLabel),
      { target: { value: "Offenbach am Main" } },
    );

    // The cards refetch `GET /me` once when they mount under the guard.
    const getCountBeforeSave = countRequests("GET");

    // Act
    fireEvent.click(screen.getByRole("button", { name: profileTexts.saveButton }));

    // Assert: the answer of the save fills the read view.
    await waitFor(() => {
      expect(
        screen.queryByText("Musterstraße 1, 60311 Offenbach am Main"),
      ).not.toBeNull();
    });
    expect(countRequests("PATCH")).toBe(1);
    expect(countRequests("GET")).toBe(getCountBeforeSave);
  });
});
