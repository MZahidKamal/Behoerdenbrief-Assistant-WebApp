/**
 * Unit tests for the page `/admin` (SCREENS S-16): it only redirects. The
 * `redirect` function of Next.js is a fake that throws like the real one,
 * so the test sees where it leads.
 */
import { describe, expect, it, vi } from "vitest";

import AdminPage from "@/app/admin/page";

// The mock is created before vi.mock runs, so the factory can use it.
const { fakeRedirect } = vi.hoisted(() => ({
  fakeRedirect: vi.fn((path: string) => {
    throw new Error(`redirect to ${path}`);
  }),
}));

vi.mock("next/navigation", () => ({
  redirect: fakeRedirect,
}));

describe("AdminPage", () => {
  it("test_admin_page_redirects_to_authorities_page", () => {
    // Act and Assert: the render ends in the redirect.
    expect(() => AdminPage()).toThrow("redirect to /admin/authorities");
    expect(fakeRedirect).toHaveBeenCalledWith("/admin/authorities");
  });
});
