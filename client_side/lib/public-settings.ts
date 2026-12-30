/**
 * The rules for the `NEXT_PUBLIC_*` settings, and their check at the start of
 * the development server (MEMORY D-372). next.config.ts loads this file, so it
 * imports nothing.
 */

// The allowed polling interval in milliseconds. The lower limit stops a
// wrong value from flooding the API; the upper limit keeps screens fresh.
const minimumPollingIntervalInMilliseconds = 1000;
const maximumPollingIntervalInMilliseconds = 60000;

// Only digits: no sign, no decimal point, no spaces, no exponent.
const wholeNumberPattern = /^\d+$/;

/**
 * The start of a secret key of Supabase. It must never reach the browser
 * (MEMORY D-052).
 */
export const supabaseSecretKeyPrefix = "sb_secret_";

/**
 * Read the polling interval from the text of its setting.
 *
 * @param pollingIntervalText - The value of `NEXT_PUBLIC_POLL_INTERVAL_MS`.
 * @returns The interval in milliseconds, from 1000 to 60000.
 * @throws Error when the value is missing, not a whole number, or out of range.
 */
export function parsePollingIntervalInMilliseconds(
  pollingIntervalText: string | undefined,
): number {
  if (!pollingIntervalText) {
    throw new Error("NEXT_PUBLIC_POLL_INTERVAL_MS is not set.");
  }

  // Check the text first, so values like "3e3" or " 3000" are refused.
  const pollingIntervalInMilliseconds = Number(pollingIntervalText);
  if (
    !wholeNumberPattern.test(pollingIntervalText) ||
    pollingIntervalInMilliseconds < minimumPollingIntervalInMilliseconds ||
    pollingIntervalInMilliseconds > maximumPollingIntervalInMilliseconds
  ) {
    throw new Error(
      `NEXT_PUBLIC_POLL_INTERVAL_MS must be a whole number from ${minimumPollingIntervalInMilliseconds} to ${maximumPollingIntervalInMilliseconds}.`,
    );
  }
  return pollingIntervalInMilliseconds;
}

/** Tell whether a text is a full http or https address. */
function isWebAddress(text: string): boolean {
  return (
    URL.canParse(text) && ["http:", "https:"].includes(new URL(text).protocol)
  );
}

/** Tell whether a text is an allowed polling interval. */
function isPollingInterval(text: string): boolean {
  try {
    parsePollingIntervalInMilliseconds(text);
    return true;
  } catch {
    return false;
  }
}

// The base64url text of a point on the curve P-256: 65 bytes without "=", the
// first one is 4. A private key has only 32 bytes, so it never fits.
const vapidPublicKeyPattern = /^B[A-P][\w-]{84}[AEIMQUYcgkosw048]$/;

/**
 * Tell whether a text has the form of a public key for push messages.
 *
 * @param text - The value of `NEXT_PUBLIC_VAPID_PUBLIC_KEY`.
 * @returns False also for a private key.
 */
export function isVapidPublicKey(text: string): boolean {
  return vapidPublicKeyPattern.test(text);
}

// The settings that may be missing, with the rule for a set one.
const optionalPublicSettings: ReadonlyArray<
  [name: string, isAllowed: (text: string) => boolean]
> = [["NEXT_PUBLIC_VAPID_PUBLIC_KEY", isVapidPublicKey]];

// Every required setting with its rule. An optional one without a rule, such
// as the DSN of Sentry, does not belong here.
const requiredPublicSettings: ReadonlyArray<
  [name: string, isAllowed: (text: string) => boolean]
> = [
  ["NEXT_PUBLIC_API_BASE_URL", isWebAddress],
  ["NEXT_PUBLIC_SUPABASE_URL", isWebAddress],
  [
    "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY",
    (text) => !text.startsWith(supabaseSecretKeyPrefix),
  ],
  ["NEXT_PUBLIC_POLL_INTERVAL_MS", isPollingInterval],
];

/**
 * Check all required settings at once, and the optional ones that are set.
 *
 * @param environment - The environment of the server, `process.env`.
 * @throws Error with the names of all missing and all wrong settings. It
 *   never holds a value, because a wrong one can be a secret.
 */
export function checkRequiredPublicSettings(
  environment: Readonly<Record<string, string | undefined>>,
): void {
  const missingNames: string[] = [];
  const wrongNames: string[] = [];
  for (const [name, isAllowed] of requiredPublicSettings) {
    const text = environment[name];
    if (!text) {
      missingNames.push(name);
    } else if (!isAllowed(text)) {
      wrongNames.push(name);
    }
  }
  for (const [name, isAllowed] of optionalPublicSettings) {
    const text = environment[name];
    if (text && !isAllowed(text)) {
      wrongNames.push(name);
    }
  }
  if (missingNames.length === 0 && wrongNames.length === 0) {
    return;
  }

  const problems = [
    ...(missingNames.length > 0 ? [`Missing: ${missingNames.join(", ")}.`] : []),
    ...(wrongNames.length > 0 ? [`Wrong: ${wrongNames.join(", ")}.`] : []),
  ];
  throw new Error(
    `The development server needs other settings in client_side/.env.local. ${problems.join(" ")} See client_side/.env.example.`,
  );
}
