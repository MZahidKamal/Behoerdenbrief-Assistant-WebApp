/**
 * Unit tests for the Supabase auth client in the browser.
 * The tests run in jsdom, where `window` exists, so getSupabaseAuthClient
 * takes the browser path. createClient is mocked, so no network call is
 * made. Each test loads a fresh module, so the kept client can never
 * leak from one test to the next. The server path is tested in
 * supabase-server.test.ts.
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

const testSupabaseUrl = "http://127.0.0.1:54321";
const testSupabasePublishableKey = "sb_publishable_test-key";
const testSupabaseSecretKey = "sb_secret_test-secret-value";

// The functions under test, loaded fresh before each test.
let getSupabaseAuthClient: () => SupabaseAuthClient;
let refreshWithTemporaryClient: () => Promise<void>;
let requestSupabaseAuth: typeof fetch;

// A fake Supabase client: an auth part and a database part (`from`).
function createFakeSupabaseClient() {
  return { auth: { fakeAuthClient: true }, from: vi.fn() };
}

// Run the function and give back the error it throws.
function getThrownError(): Error {
  try {
    getSupabaseAuthClient();
  } catch (error) {
    if (error instanceof Error) {
      return error;
    }
  }
  throw new Error("getSupabaseAuthClient did not throw an Error.");
}

beforeEach(async () => {
  // A fresh module per test: the kept client of the last test is gone.
  vi.resetModules();
  createClientMock.mockReset();
  createClientMock.mockImplementation(createFakeSupabaseClient);
  vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", testSupabaseUrl);
  vi.stubEnv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", testSupabasePublishableKey);
  ({ getSupabaseAuthClient, refreshWithTemporaryClient } = await import(
    "@/lib/supabase"
  ));
  ({ requestSupabaseAuth } = await import("@/lib/auth-request"));
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("refreshWithTemporaryClient", () => {
  // A temporary client whose refresh ends when the test says so.
  function createRunningClient() {
    let endRefresh = (): void => undefined;
    const auth = {
      getSession: vi.fn(
        () =>
          new Promise<void>((resolve) => {
            endRefresh = resolve;
          }),
      ),
      dispose: vi.fn(async () => undefined),
    };
    createClientMock.mockImplementation(() => ({ auth }));
    return { auth, endRefresh: () => endRefresh() };
  }

  it("test_temporary_client_shares_the_storage_and_starts_no_timer", async () => {
    const { endRefresh } = createRunningClient();

    const refresh = refreshWithTemporaryClient();

    expect(createClientMock).toHaveBeenCalledExactlyOnceWith(
      testSupabaseUrl,
      testSupabasePublishableKey,
      expect.objectContaining({
        auth: expect.objectContaining({
          autoRefreshToken: false,
          storageKey: "sb-127-auth-token",
        }),
        global: { fetch: requestSupabaseAuth },
      }),
    );
    endRefresh();
    await refresh;
  });

  it("test_temporary_client_is_disposed_only_after_its_refresh", async () => {
    const { auth, endRefresh } = createRunningClient();
    const refresh = refreshWithTemporaryClient();
    await Promise.resolve();
    expect(auth.getSession).toHaveBeenCalledTimes(1);
    expect(auth.dispose).not.toHaveBeenCalled();

    endRefresh();
    await refresh;

    expect(auth.dispose).toHaveBeenCalledTimes(1);
  });

  it("test_calls_at_the_same_time_share_one_temporary_client", async () => {
    const { endRefresh } = createRunningClient();
    const refreshes = [refreshWithTemporaryClient(), refreshWithTemporaryClient()];
    endRefresh();
    await Promise.all(refreshes);
    expect(createClientMock).toHaveBeenCalledTimes(1);

    const nextRefresh = refreshWithTemporaryClient();
    endRefresh();
    await nextRefresh;

    expect(createClientMock).toHaveBeenCalledTimes(2);
  });
});

describe("getSupabaseAuthClient in the browser", () => {
  it("test_get_supabase_auth_client_creates_client_with_url_key_and_auth_options_when_called", () => {
    // Act
    getSupabaseAuthClient();

    // Assert
    expect(createClientMock).toHaveBeenCalledOnce();
    expect(createClientMock).toHaveBeenCalledWith(
      testSupabaseUrl,
      testSupabasePublishableKey,
      {
        auth: {
          persistSession: true,
          autoRefreshToken: true,
          detectSessionInUrl: false,
          storageKey: "sb-127-auth-token",
          storage: {
            getItem: expect.any(Function),
            setItem: expect.any(Function),
            removeItem: expect.any(Function),
          },
        },
        // Each request has a time limit (SECURITY §4.2).
        global: { fetch: requestSupabaseAuth },
      },
    );
  });

  it("test_get_supabase_auth_client_returns_only_auth_part_when_called", () => {
    // Act
    const supabaseAuthClient = getSupabaseAuthClient();

    // Assert
    const fakeSupabaseClient = createClientMock.mock.results[0].value;
    expect(supabaseAuthClient).toBe(fakeSupabaseClient.auth);
    expect(supabaseAuthClient).not.toHaveProperty("from");
  });

  it("test_get_supabase_auth_client_returns_same_client_and_creates_once_when_called_twice", () => {
    // Act
    const firstSupabaseAuthClient = getSupabaseAuthClient();
    const secondSupabaseAuthClient = getSupabaseAuthClient();

    // Assert
    expect(firstSupabaseAuthClient).toBe(secondSupabaseAuthClient);
    expect(createClientMock).toHaveBeenCalledOnce();
  });

  it("test_get_supabase_auth_client_throws_when_url_is_missing", () => {
    // Arrange
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", undefined);

    // Act and Assert
    expect(() => getSupabaseAuthClient()).toThrow(
      "NEXT_PUBLIC_SUPABASE_URL is not set.",
    );
    expect(createClientMock).not.toHaveBeenCalled();
  });

  it("test_get_supabase_auth_client_throws_when_publishable_key_is_missing", () => {
    // Arrange
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", undefined);

    // Act and Assert
    expect(() => getSupabaseAuthClient()).toThrow(
      "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY is not set.",
    );
    expect(createClientMock).not.toHaveBeenCalled();
  });

  it("test_get_supabase_auth_client_throws_without_key_in_message_when_key_is_secret_key", () => {
    // Arrange
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", testSupabaseSecretKey);

    // Act
    const thrownError = getThrownError();

    // Assert
    expect(thrownError.message).toContain("holds a secret key");
    expect(thrownError.message).not.toContain(testSupabaseSecretKey);
    expect(createClientMock).not.toHaveBeenCalled();
  });
});
