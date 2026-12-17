/**
 * Tests for the way from the profile completion form to the home page
 * (SCREENS S-08, §1.1; MEMORY D-237): the real UserRouteGuard around the
 * real form. After the save only the guard navigates, once. The API
 * client, the App Router and the login status are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ProfileCompletionForm } from "@/features/profile/components/ProfileCompletionForm";
import { UserRouteGuard } from "@/features/users/components/UserRouteGuard";
import type { OwnAccount } from "@/features/users/login-redirect";
import englishMessages from "@/messages/en.json";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, fakeRouter } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  fakeRouter: { replace: vi.fn(), push: vi.fn() },
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

// The fake router does not change the path, as a slow navigation would
// not; so a second replace would show up in the count.
vi.mock("next/navigation", () => ({
  usePathname: () => "/complete-profile",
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
const completeProfileTexts = englishMessages.completeProfile;

// The answer of the save: the account is now active.
const activeAccount: OwnAccount = {
  ...buildOwnAccount("active", true),
  address: {
    address_line: "Musterstraße 1",
    postal_code: "60311",
    city: "Frankfurt am Main",
  },
};

/** Render the guard around the form, as `app/(user)/layout.tsx` does. */
function renderGuardedForm() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <UserRouteGuard>
          <ProfileCompletionForm />
        </UserRouteGuard>
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

/** Fill the form with a valid invented address and save it. */
async function saveValidAddress() {
  const addressLineInput = await screen.findByLabelText(
    completeProfileTexts.addressLineLabel,
  );
  fireEvent.change(addressLineInput, { target: { value: "Musterstraße 1" } });
  fireEvent.change(screen.getByLabelText(completeProfileTexts.postalCodeLabel), {
    target: { value: "60311" },
  });
  fireEvent.change(screen.getByLabelText(completeProfileTexts.cityLabel), {
    target: { value: "Frankfurt am Main" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: completeProfileTexts.submit }),
  );
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  fakeRouter.replace.mockReset();
  fakeRouter.push.mockReset();
  // `GET /me` gives the verified account; `PATCH /me` the active one.
  fakeApiClient.requestApi.mockImplementation(
    async (_path: string, requestOptions: { method: string }) =>
      requestOptions.method === "PATCH"
        ? activeAccount
        : buildOwnAccount("verified", false),
  );
});

describe("Profile completion under UserRouteGuard", () => {
  it("test_profile_completion_flow_replaces_with_dashboard_once", async () => {
    // Arrange
    renderGuardedForm();

    // Act
    await saveValidAddress();
    await waitFor(() => {
      expect(fakeRouter.replace).toHaveBeenCalled();
    });
    // Let every effect and callback of the save run.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    // Assert: exactly one navigation, by the guard.
    expect(fakeRouter.replace).toHaveBeenCalledTimes(1);
    expect(fakeRouter.replace).toHaveBeenCalledWith("/dashboard");
    expect(fakeRouter.push).not.toHaveBeenCalled();
  });

  it("test_profile_completion_flow_removes_form_after_save", async () => {
    // Arrange
    renderGuardedForm();

    // Act
    await saveValidAddress();

    // Assert: the guard shows its loading text instead of the page, so no
    // hidden form keeps the old state.
    await waitFor(() => {
      expect(
        screen.queryByRole("button", { name: completeProfileTexts.submit }),
      ).toBeNull();
    });
    expect(
      screen.queryByText(englishMessages.userRouteGuard.loadingText),
    ).not.toBeNull();
  });
});
