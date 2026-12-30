/**
 * The push functions of the browser (PRD P-03, TASKS T-323). A browser talks
 * to its push service here, so every step has a time limit. The address and
 * the keys of a subscription are as good as passwords (SECURITY §2): they
 * leave this file only for the request to our API.
 */
import type { components } from "@/lib/api/schema";
import { isVapidPublicKey } from "@/lib/public-settings";
import { waitAtMost } from "@/lib/time-limit";

/** What this browser can do. */
export type PushSupport = "supported" | "home_screen_needed" | "unsupported";

/** The part of the request that comes from the subscription. */
export type PushSubscriptionValues = Pick<
  components["schemas"]["PushSubscriptionRequest"],
  "endpoint_url" | "public_key" | "authentication_secret"
>;

/** The browser did not finish a push step. It holds no detail on purpose. */
export class PushBrowserError extends Error {
  /** Create the error with a fixed text. */
  constructor() {
    super("The browser did not finish a push step.");
    this.name = "PushBrowserError";
  }
}

/** The longest time for one step that needs no other server. */
export const browserStepLimitInMilliseconds = 10_000;

/** The longest time for a new subscription; the push service answers it. */
export const subscribeLimitInMilliseconds = 30_000;

// A fast answer for a step that did not end in time.
const stepTimedOut = Symbol("stepTimedOut");

/** Wait for a step of the browser, but not longer than the limit. */
async function waitForStep<Result>(
  step: Promise<Result>,
  limitInMilliseconds = browserStepLimitInMilliseconds,
): Promise<Result> {
  // The box tells "no subscription" (null) from "no answer in time".
  const answer = await waitAtMost(
    step.then((result) => ({ result })),
    limitInMilliseconds,
  );
  const { result } = answer ?? { result: stepTimedOut };
  if (result === stepTimedOut) {
    throw new PushBrowserError();
  }
  return result as Result;
}

/** Tell whether this is an iPhone or an iPad; an iPad calls itself a Mac. */
function isIosDevice(): boolean {
  return (
    /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.userAgent.includes("Macintosh") && navigator.maxTouchPoints > 1)
  );
}

/** Tell whether the app runs from the home screen. */
function isInstalledApp(): boolean {
  return window.matchMedia("(display-mode: standalone)").matches;
}

/**
 * Tell what this browser can do. On iPhone and iPad only an app on the home
 * screen has push messages (iOS 16.4 or later).
 *
 * @returns The kind of support.
 */
export function getPushSupport(): PushSupport {
  if (
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  ) {
    return "supported";
  }
  return isIosDevice() && !isInstalledApp()
    ? "home_screen_needed"
    : "unsupported";
}

/**
 * Read the public key of our server.
 *
 * @returns The key, or null when push is off on this server. A key in a wrong
 *   form counts as off too, because no browser takes it.
 */
export function readVapidPublicKey(): string | null {
  // Written out in full: Next.js puts the value in only in this form.
  const publicKey = process.env.NEXT_PUBLIC_VAPID_PUBLIC_KEY;
  return publicKey && isVapidPublicKey(publicKey) ? publicKey : null;
}

/** Turn a base64url text into its bytes. */
function decodeBase64Url(text: string): Uint8Array<ArrayBuffer> {
  const base64Text = text.replaceAll("-", "+").replaceAll("_", "/");
  return Uint8Array.from(atob(base64Text), (character) =>
    character.charCodeAt(0),
  );
}

/** Give the push manager of our service worker. */
async function getPushManager(): Promise<PushManager> {
  // `ready` never ends when the registration has failed.
  const registration = await waitForStep(navigator.serviceWorker.ready);
  return registration.pushManager;
}

/**
 * Read the subscription of this browser. It never asks for a permission.
 *
 * @returns The subscription, or null when there is none.
 * @throws PushBrowserError or an error of the browser.
 */
export async function readBrowserSubscription(): Promise<PushSubscription | null> {
  const pushManager = await getPushManager();
  return waitForStep(pushManager.getSubscription());
}

/**
 * Remove the subscription from the browser, so nothing shows here any more.
 *
 * @returns True when the browser has none now; false when that is not known.
 */
export async function removeBrowserSubscription(): Promise<boolean> {
  try {
    const subscription = await readBrowserSubscription();
    if (subscription === null) {
      return true;
    }
    await waitForStep(subscription.unsubscribe());
    return (await readBrowserSubscription()) === null;
  } catch {
    return false;
  }
}

/**
 * Create a subscription. The permission must be there already: Safari then
 * needs no click for this step.
 *
 * @param publicKey - The public key of our server.
 * @param onLateSubscription - Gets a subscription that came after the limit.
 * @returns The new subscription.
 * @throws PushBrowserError after the limit, or an error of the browser.
 */
export async function createBrowserSubscription(
  publicKey: string,
  onLateSubscription: (subscription: PushSubscription) => void,
): Promise<PushSubscription> {
  const pushManager = await getPushManager();
  const step = pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: decodeBase64Url(publicKey),
  });
  try {
    return await waitForStep(step, subscribeLimitInMilliseconds);
  } catch (subscribeError) {
    // Nothing happens here when the step itself has failed.
    step.then(onLateSubscription, () => undefined);
    throw subscribeError;
  }
}

/**
 * Tell whether a subscription was made for another key than ours. Our server
 * cannot send to it.
 *
 * @param subscription - The subscription of the browser.
 * @param publicKey - The public key of our server.
 * @returns False also when the browser does not tell the key.
 */
export function hasOtherServerKey(
  subscription: PushSubscription,
  publicKey: string,
): boolean {
  const usedKey = subscription.options.applicationServerKey;
  if (usedKey === null) {
    return false;
  }
  const usedBytes = new Uint8Array(usedKey);
  const ownBytes = decodeBase64Url(publicKey);
  return (
    usedBytes.length !== ownBytes.length ||
    usedBytes.some((byte, index) => byte !== ownBytes[index])
  );
}

/**
 * Read the values that our API needs.
 *
 * @param subscription - The subscription of the browser.
 * @returns The address and the two keys. Never log or store them.
 * @throws PushBrowserError when one is missing.
 */
export function readSubscriptionValues(
  subscription: PushSubscription,
): PushSubscriptionValues {
  const { endpoint, keys } = subscription.toJSON();
  if (!endpoint || !keys?.p256dh || !keys.auth) {
    throw new PushBrowserError();
  }
  return {
    endpoint_url: endpoint,
    public_key: keys.p256dh,
    authentication_secret: keys.auth,
  };
}

/**
 * Make a value that shows a change of the address or of a key.
 *
 * @param values - The values of the subscription.
 * @returns The SHA-256 value as text. The address cannot be read from it.
 */
export async function createFingerprint(
  values: PushSubscriptionValues,
): Promise<string> {
  const text = [
    values.endpoint_url,
    values.public_key,
    values.authentication_secret,
  ].join("\n");
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(text),
  );
  return Array.from(new Uint8Array(digest), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}
