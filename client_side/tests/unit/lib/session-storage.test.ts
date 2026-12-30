/**
 * Unit tests for the place of the login session (SECURITY §4.2, T-464). The
 * Supabase client is the real one, so an update of the library that uses
 * another key or another storage fails here.
 */
// The test compares the app with the default of the library itself.
// eslint-disable-next-line no-restricted-imports
import { createClient } from "@supabase/supabase-js";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const storageKey = "invented-session-key";

// Each test gets fresh modules, because they remember the state of the page.
let appSessionStorage: typeof import("@/lib/session-storage");

beforeEach(async () => {
  vi.resetModules();
  window.localStorage.clear();
  appSessionStorage = await import("@/lib/session-storage");
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  window.localStorage.clear();
});

describe("the key of the session", () => {
  it.each(["http://127.0.0.1:54321", "https://inventedproject.supabase.co"])(
    "test_app_and_library_use_the_same_key_for_%s",
    async (supabaseUrl) => {
      // Arrange: a client with the default key tells which key it reads.
      const publishableKey = "sb_publishable_invented";
      const defaultStorage = {
        getItem: vi.fn(() => null),
        setItem: vi.fn(),
        removeItem: vi.fn(),
      };
      const defaultClient = createClient(supabaseUrl, publishableKey, {
        auth: { storage: defaultStorage, autoRefreshToken: false },
      });
      vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", supabaseUrl);
      vi.stubEnv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", publishableKey);
      const { getSupabaseAuthClient } = await import("@/lib/supabase");
      const getItemSpy = vi.spyOn(Storage.prototype, "getItem");

      // Act
      await defaultClient.auth.getSession();
      const authClient = getSupabaseAuthClient();
      await authClient.getSession();
      await authClient.stopAutoRefresh();

      // Assert: the users stay logged in, and the app removes the right key.
      const [defaultKey] = defaultStorage.getItem.mock.calls[0] as unknown[];
      expect(defaultKey).toMatch(/^sb-.+-auth-token$/);
      expect(getItemSpy).toHaveBeenCalledWith(defaultKey);
      window.localStorage.setItem(String(defaultKey), "invented");
      appSessionStorage = await import("@/lib/session-storage");
      appSessionStorage.removeStoredSession();
      expect(window.localStorage.getItem(String(defaultKey))).toBeNull();
    },
  );
});

describe("the storage", () => {
  it("test_storage_reads_writes_and_removes_in_local_storage", () => {
    const storage = appSessionStorage.createSessionStorage(storageKey);

    storage?.setItem(storageKey, "invented");
    expect(window.localStorage.getItem(storageKey)).toBe("invented");
    expect(storage?.getItem(storageKey)).toBe("invented");
    storage?.removeItem(storageKey);
    expect(window.localStorage.getItem(storageKey)).toBeNull();
    // The probe of the browser storage leaves nothing behind.
    expect(window.localStorage).toHaveLength(0);
  });

  it("test_browser_without_a_storage_keeps_the_default_of_the_library", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("Invented storage failure.");
    });

    expect(appSessionStorage.createSessionStorage(storageKey)).toBeUndefined();
    expect(appSessionStorage.isStoredSessionGone()).toBe(false);
    expect(() => appSessionStorage.removeStoredSession()).not.toThrow();
  });

  it("test_page_whose_session_ended_saves_no_new_session", () => {
    const storage = appSessionStorage.createSessionStorage(storageKey);
    appSessionStorage.refuseNewSessions();

    expect(() => storage?.setItem(storageKey, "invented")).toThrow();
    expect(window.localStorage.getItem(storageKey)).toBeNull();
    // Another value, for example the code verifier, is no session.
    storage?.setItem(`${storageKey}-code-verifier`, "invented");
    expect(
      window.localStorage.getItem(`${storageKey}-code-verifier`),
    ).toBe("invented");
  });

  it("test_removal_that_the_browser_ignores_is_an_error", () => {
    appSessionStorage.createSessionStorage(storageKey);
    window.localStorage.setItem(storageKey, "invented");
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(
      () => undefined,
    );

    expect(() => appSessionStorage.removeStoredSession()).toThrow();
  });
});
