/**
 * Component tests for the admin page `/admin/authorities` (SCREENS S-17).
 * The page shows the authorities view, which reads its texts with
 * useTranslations and its list with TanStack Query, so the test renders it
 * inside both providers with the real English messages and a list that is
 * already known, as under AdminRouteGuard. The login status is a fake.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import AdminAuthoritiesPage, { instant } from "@/app/admin/authorities/page";
import { adminAuthorityListQueryKey } from "@/features/admin/hooks/useAdminAccessCheck";
import englishMessages from "@/messages/en.json";

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: null,
    getAccessToken: async () => "invented-access-token",
  }),
}));

describe("AdminAuthoritiesPage", () => {
  it("test_render_admin_authorities_page_shows_title", () => {
    // Arrange
    const queryClient = new QueryClient({
      defaultOptions: { queries: { staleTime: Infinity } },
    });
    queryClient.setQueryData(adminAuthorityListQueryKey, { items: [] });

    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={queryClient}>
          <AdminAuthoritiesPage />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );

    // Assert
    const heading = screen.queryByRole("heading", { level: 1 });
    expect(heading).not.toBeNull();
    expect((heading as HTMLElement).textContent).toBe(
      englishMessages.adminAuthorities.title,
    );
  });

  it("test_admin_authorities_page_opts_out_of_instant_validation", () => {
    // Assert: the guards wait for the account and the admin access, so the
    // page cannot be instant (MEMORY D-237, D-293).
    expect(instant).toBe(false);
  });
});
