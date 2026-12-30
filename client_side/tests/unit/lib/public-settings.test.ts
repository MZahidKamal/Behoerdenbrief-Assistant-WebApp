/**
 * Tests for the check of the required `NEXT_PUBLIC_*` settings and its use in
 * next.config.ts (MEMORY D-151, D-372). All values are invented.
 */
import {
  PHASE_DEVELOPMENT_SERVER,
  PHASE_PRODUCTION_BUILD,
  PHASE_PRODUCTION_SERVER,
} from "next/constants";
import { afterEach, describe, expect, it, vi } from "vitest";

import { checkRequiredPublicSettings } from "@/lib/public-settings";
import getNextConfig from "@/next.config";
import developmentPlaywrightConfig from "@/playwright.development.config";
import { inventedPublicKey } from "@/tests/support/fake-push-browser";

const rightSettings = {
  NEXT_PUBLIC_API_BASE_URL: "http://127.0.0.1:8000",
  NEXT_PUBLIC_SUPABASE_URL: "https://project.example.test",
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_invented",
  NEXT_PUBLIC_POLL_INTERVAL_MS: "3000",
};
type SettingName = keyof typeof rightSettings;
const settingNames = Object.keys(rightSettings) as SettingName[];

/** Give the message of the check, or null when all settings are right. */
function getCheckMessage(
  changes: Partial<
    Record<SettingName | "NEXT_PUBLIC_VAPID_PUBLIC_KEY", string | undefined>
  >,
): string | null {
  try {
    checkRequiredPublicSettings({ ...rightSettings, ...changes });
    return null;
  } catch (error) {
    return (error as Error).message;
  }
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("checkRequiredPublicSettings", () => {
  it("test_right_settings_pass_without_the_optional_ones", () => {
    expect(getCheckMessage({})).toBeNull();
  });

  it.each(settingNames)("test_missing_or_empty_%s_is_named_alone", (name) => {
    const expectedMessage =
      "The development server needs other settings in client_side/.env.local. " +
      `Missing: ${name}. See client_side/.env.example.`;
    expect(getCheckMessage({ [name]: undefined })).toBe(expectedMessage);
    expect(getCheckMessage({ [name]: "" })).toBe(expectedMessage);
  });

  it.each<[SettingName, string]>([
    ["NEXT_PUBLIC_API_BASE_URL", "127.0.0.1-wrong"],
    ["NEXT_PUBLIC_API_BASE_URL", "ftp://wrong.example.test"],
    ["NEXT_PUBLIC_SUPABASE_URL", "wrong.example.test"],
    ["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", "sb_secret_wrong"],
    ["NEXT_PUBLIC_POLL_INTERVAL_MS", "999"],
    ["NEXT_PUBLIC_POLL_INTERVAL_MS", "60001"],
    ["NEXT_PUBLIC_POLL_INTERVAL_MS", "3e3"],
  ])("test_wrong_%s_is_named_without_its_value_%s", (name, value) => {
    const message = getCheckMessage({ [name]: value });
    expect(message).toContain(`Wrong: ${name}.`);
    expect(message).not.toContain("Missing");
    expect(message).not.toContain(value);
  });

  it("test_all_missing_and_wrong_names_are_in_one_message", () => {
    expect(
      getCheckMessage({
        NEXT_PUBLIC_API_BASE_URL: undefined,
        NEXT_PUBLIC_SUPABASE_URL: "wrong",
        NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "sb_secret_wrong",
        NEXT_PUBLIC_POLL_INTERVAL_MS: undefined,
      }),
    ).toContain(
      "Missing: NEXT_PUBLIC_API_BASE_URL, NEXT_PUBLIC_POLL_INTERVAL_MS. " +
        "Wrong: NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY.",
    );
  });

  it.each([undefined, "", inventedPublicKey])(
    "test_public_key_for_push_may_be_%s",
    (value) => {
      expect(
        getCheckMessage({ NEXT_PUBLIC_VAPID_PUBLIC_KEY: value }),
      ).toBeNull();
    },
  );

  it.each([
    ["private_key", "a".repeat(43)],
    ["padding", `${inventedPublicKey}=`],
    ["short_key", inventedPublicKey.slice(1)],
    ["other_first_byte", `C${inventedPublicKey.slice(1)}`],
    ["not_base64url", inventedPublicKey.replace("BA", "BA+").slice(0, 87)],
  ])("test_public_key_for_push_with_%s_is_wrong", (_name, value) => {
    const message = getCheckMessage({ NEXT_PUBLIC_VAPID_PUBLIC_KEY: value });
    expect(message).toContain("Wrong: NEXT_PUBLIC_VAPID_PUBLIC_KEY.");
    expect(message).not.toContain(value);
  });
});

describe("next.config.ts", () => {
  it("test_only_the_development_server_checks_the_settings", () => {
    for (const name of settingNames) {
      vi.stubEnv(name, undefined);
    }

    expect(() => getNextConfig(PHASE_DEVELOPMENT_SERVER)).toThrow(
      "NEXT_PUBLIC_POLL_INTERVAL_MS",
    );
    // The build in the CI has no values (MEMORY D-151).
    for (const phase of [PHASE_PRODUCTION_BUILD, PHASE_PRODUCTION_SERVER]) {
      expect(getNextConfig(phase).cacheComponents).toBe(true);
    }
  });

  it("test_development_server_starts_with_right_settings", () => {
    for (const name of settingNames) {
      vi.stubEnv(name, rightSettings[name]);
    }

    expect(getNextConfig(PHASE_DEVELOPMENT_SERVER).cacheComponents).toBe(true);
  });

  it("test_development_checks_of_playwright_have_all_settings", () => {
    const { webServer } = developmentPlaywrightConfig;
    const environment = Array.isArray(webServer) ? {} : (webServer?.env ?? {});

    expect(() => checkRequiredPublicSettings(environment)).not.toThrow();
  });
});
