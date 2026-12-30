/**
 * A short text for a device in the list of devices, for example "Chrome on
 * Android" (TASKS T-323). It has no version and no exact model.
 */

/** What the browser says about itself. */
export type BrowserIdentity = { userAgent: string; maxTouchPoints: number };

// The order matters: Edge, Opera and Samsung Internet also call themselves
// Chrome, and Chrome also calls itself Safari.
const browserPatterns: ReadonlyArray<[name: string, pattern: RegExp]> = [
  ["Edge", /\bEdg(e|A|iOS)?\//],
  ["Opera", /\b(OPR|OPT)\//],
  ["Samsung Internet", /\bSamsungBrowser\//],
  ["Firefox", /\b(Firefox|FxiOS)\//],
  ["Chrome", /\b(Chrome|CriOS)\//],
  ["Safari", /\bVersion\/\S+ .*Safari\//],
];

// Android also calls itself Linux, and an iPhone "like Mac OS X".
const systemPatterns: ReadonlyArray<[name: string, pattern: RegExp]> = [
  ["iPhone", /\biPhone\b/],
  ["iPad", /\biPad\b/],
  ["Android", /\bAndroid\b/],
  ["Windows", /\bWindows\b/],
  ["ChromeOS", /\bCrOS\b/],
  ["macOS", /\bMacintosh\b/],
  ["Linux", /\bLinux\b/],
];

/** Give the name of the first pattern that fits. */
function findName(
  patterns: ReadonlyArray<[name: string, pattern: RegExp]>,
  userAgent: string,
): string | undefined {
  return patterns.find(([, pattern]) => pattern.test(userAgent))?.[0];
}

/**
 * Describe the device of the user.
 *
 * @param browserIdentity - `navigator`, or the same two values in a test.
 * @returns The text, or null when nothing is clear; the page then shows a
 *   neutral text in the language of the user.
 */
export function describeDevice({
  userAgent,
  maxTouchPoints,
}: BrowserIdentity): string | null {
  const browserName = findName(browserPatterns, userAgent);
  let systemName = findName(systemPatterns, userAgent);
  // An iPad calls itself a Mac, but no Mac has a touch screen.
  if (systemName === "macOS" && maxTouchPoints > 1) {
    systemName = "iPad";
  }
  if (browserName !== undefined && systemName !== undefined) {
    return `${browserName} on ${systemName}`;
  }
  return browserName ?? systemName ?? null;
}
