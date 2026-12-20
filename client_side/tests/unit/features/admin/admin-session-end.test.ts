/**
 * Unit tests for the sign-out before a new admin login (SCREENS S-16;
 * SECURITY §4.2). The Supabase auth client is a fake, so no network call
 * is made.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import { signOutForNewAdminLogin } from "@/features/admin/admin-session-end";
import { takeDeliberateLogout } from "@/lib/session-end";

// The mock is created before vi.mock runs, so the factory can use it.
const fakeAuthClient = vi.hoisted(() => ({ signOut: vi.fn() }));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => fakeAuthClient,
}));

beforeEach(() => {
  fakeAuthClient.signOut.mockReset();
  fakeAuthClient.signOut.mockResolvedValue({ error: null });
});

describe("signOutForNewAdminLogin", () => {
  it("test_sign_out_for_new_admin_login_uses_local_scope", async () => {
    // Act
    await signOutForNewAdminLogin();

    // Assert: the scope of the Logout button, but no deliberate-logout
    // mark, so the login page keeps the admin page in `next`.
    expect(fakeAuthClient.signOut).toHaveBeenCalledExactlyOnceWith({
      scope: "local",
    });
    expect(takeDeliberateLogout()).toBe(false);
  });
});
