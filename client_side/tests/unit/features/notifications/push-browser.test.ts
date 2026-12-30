/**
 * Unit tests for what the browser can do and says about itself (TASKS T-323).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { describeDevice } from "@/features/notifications/device-description";
import {
  getPushSupport,
  readVapidPublicKey,
} from "@/features/notifications/push-browser";
import {
  FakePushBrowser,
  inventedPublicKey,
} from "@/tests/support/fake-push-browser";

const iPhoneSafari =
  "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 " +
  "(KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1";
const macSafari =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 " +
  "(KHTML, like Gecko) Version/17.4 Safari/605.1.15";
const windowsChrome =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " +
  "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36";
const androidChrome =
  "Mozilla/5.0 (Linux; Android 10; SM-G991B) AppleWebKit/537.36 " +
  "(KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36";

/** Set what the browser says about itself. */
function setBrowser(
  userAgent: string,
  maxTouchPoints = 0,
  isInstalled = false,
) {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(userAgent);
  Object.defineProperty(navigator, "maxTouchPoints", {
    configurable: true,
    value: maxTouchPoints,
  });
  vi.stubGlobal("matchMedia", () => ({ matches: isInstalled }));
}

describe("getPushSupport", () => {
  const browser = new FakePushBrowser();

  afterEach(() => {
    browser.uninstall();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    Reflect.deleteProperty(navigator, "maxTouchPoints");
  });

  it.each([
    ["iphone_tab", iPhoneSafari, 5, false, "home_screen_needed"],
    ["ipad_tab", macSafari, 5, false, "home_screen_needed"],
    ["old_iphone_app", iPhoneSafari, 5, true, "unsupported"],
    ["mac", macSafari, 0, false, "unsupported"],
    ["windows", windowsChrome, 10, false, "unsupported"],
  ])(
    "test_%s_without_push_functions",
    (_name, userAgent, maxTouchPoints, isInstalled, support) => {
      setBrowser(userAgent, maxTouchPoints, isInstalled);
      expect(getPushSupport()).toBe(support);
    },
  );

  it("test_browser_with_push_functions_is_supported", () => {
    setBrowser(iPhoneSafari, 5, true);
    browser.install();
    expect(getPushSupport()).toBe("supported");
  });
});

describe("readVapidPublicKey", () => {
  beforeEach(() => {
    vi.unstubAllEnvs();
  });

  it.each([
    ["set", inventedPublicKey, inventedPublicKey],
    ["missing", undefined, null],
    ["empty", "", null],
    ["private", "A".repeat(43), null],
  ])("test_%s_key", (_name, value, expectedKey) => {
    vi.stubEnv("NEXT_PUBLIC_VAPID_PUBLIC_KEY", value);
    expect(readVapidPublicKey()).toBe(expectedKey);
    vi.unstubAllEnvs();
  });
});

describe("describeDevice", () => {
  it.each([
    [androidChrome, 5, "Chrome on Android"],
    [windowsChrome, 0, "Chrome on Windows"],
    [`${windowsChrome} Edg/140.0.0.0`, 0, "Edge on Windows"],
    [`${windowsChrome} OPR/120.0.0.0`, 0, "Opera on Windows"],
    [iPhoneSafari, 5, "Safari on iPhone"],
    [macSafari, 0, "Safari on macOS"],
    [macSafari, 5, "Safari on iPad"],
    [
      "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0",
      0,
      "Firefox on Linux",
    ],
    // An app on the home screen of an iPhone does not name its browser.
    [
      "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) " +
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
      5,
      "iPhone",
    ],
    ["Something/1.0", 0, null],
    ["", 0, null],
  ])("test_%s_with_%i_points_is_%s", (userAgent, maxTouchPoints, text) => {
    expect(describeDevice({ userAgent, maxTouchPoints })).toBe(text);
  });

  it("test_text_has_no_version_and_no_model", () => {
    const text = describeDevice({ userAgent: androidChrome, maxTouchPoints: 5 });
    expect(text).not.toMatch(/\d|SM-/);
  });
});
