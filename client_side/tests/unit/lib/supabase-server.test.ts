// @vitest-environment node
/**
 * Unit tests for the Supabase auth client during a server render.
 * The first line runs this file in Node.js instead of jsdom. Node.js has
 * no `window`, like a server render of a Client Component, so
 * getSupabaseAuthClient must throw and never create a client
 * (MEMORY D-145).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SupabaseAuthClient } from "@/lib/supabase";

// The mock is created before vi.mock runs, so the factory can use it.
const { createClientMock } = vi.hoisted(() => ({
  createClientMock: vi.fn(),
}));

vi.mock("@supabase/supabase-js", () => ({
  createClient: createClientMock,
}));

// The function under test, loaded fresh before each test.
let getSupabaseAuthClient: () => SupabaseAuthClient;

beforeEach(async () => {
  // A fresh module per test, as in the browser tests.
  vi.resetModules();
  createClientMock.mockReset();
  // A fake client, so a missing window check shows as "client created",
  // not as a crash on undefined.
  createClientMock.mockReturnValue({ auth: {} });
  // Valid values, so the only reason to throw is the missing window.
  vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "http://127.0.0.1:54321");
  vi.stubEnv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test-key");
  ({ getSupabaseAuthClient } = await import("@/lib/supabase"));
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("getSupabaseAuthClient on the server", () => {
  it("test_get_supabase_auth_client_throws_and_creates_no_client_when_called_on_server", () => {
    // Act and Assert
    expect(() => getSupabaseAuthClient()).toThrow(
      "works only in the browser",
    );
    expect(createClientMock).not.toHaveBeenCalled();
  });
});
