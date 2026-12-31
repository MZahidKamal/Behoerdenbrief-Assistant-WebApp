/**
 * A fake push service for the E2E tests of TASKS T-323: the push functions of
 * the browser, and the push part of our API behind a real local server.
 * The fake keeps its subscription in the browser storage, so all tabs and all
 * page loads of one browser share it, like a real one.
 */
import type { Page } from "@playwright/test";

import {
  buildMockSupabaseSession,
  type MockSupabaseSession,
} from "@/tests/e2e/support/mock-supabase-auth";
import type {
  LocalAnswer,
  LocalRequest,
} from "@/tests/e2e/support/real-servers";

/** The user who comes after the invented first user. */
export const secondUserId = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d";

export const pushDevicesPath = "/api/v1/me/push-subscriptions";

/** What the fake browser does; without a value it works. */
export type FakePushSettings = {
  /** The answer of the user to the question; "granted" by default. */
  permissionAnswer?: NotificationPermission;
  /** True when the next `unsubscribe` gets lost. */
  isNextUnsubscribeLost?: boolean;
};

const settingsKey = "e2e-push-settings";
const subscriptionKey = "e2e-push-address";
const stepsKey = "e2e-push-steps";

// Invented keys of the browser. The real API checks them, so the public key is
// a real point of P-256. The private key and the secret decode to public texts.
const browserKeys = {
  p256dh:
    "BBYd__aGX1aLc_Vdv4RS7WKL0O_261m90rAtmN2kFpt9Wg422nMmvK8UCnIVDlYR63D04Iddk2hOJibaH1shGOo",
  auth: "ZnVsbC1zdGFjay10ZXN0cw",
};

/** Put the fake push functions into every tab of the browser. */
export async function installFakePush(page: Page): Promise<void> {
  await page.context().addInitScript(
    (keys) => {
      const readSettings = () =>
        JSON.parse(localStorage.getItem(keys.settingsKey) ?? "{}") as {
          permission?: NotificationPermission;
          permissionAnswer?: NotificationPermission;
          isNextUnsubscribeLost?: boolean;
        };
      const changeSettings = (changes: object) => {
        localStorage.setItem(
          keys.settingsKey,
          JSON.stringify({ ...readSettings(), ...changes }),
        );
      };
      const addStep = (step: string) => {
        const steps = JSON.parse(
          localStorage.getItem(keys.stepsKey) ?? "[]",
        ) as string[];
        localStorage.setItem(keys.stepsKey, JSON.stringify([...steps, step]));
      };
      const buildSubscription = (address: string, publicKey: ArrayBuffer) => ({
        endpoint: address,
        options: { applicationServerKey: publicKey, userVisibleOnly: true },
        toJSON: () => ({
          endpoint: address,
          keys: keys.browserKeys,
        }),
        unsubscribe: async () => {
          addStep("unsubscribe");
          if (readSettings().isNextUnsubscribeLost) {
            changeSettings({ isNextUnsubscribeLost: false });
            await new Promise(() => undefined);
          }
          localStorage.removeItem(keys.subscriptionKey);
          return true;
        },
      });
      const toBuffer = (text: string) =>
        Uint8Array.from(
          atob(text.replaceAll("-", "+").replaceAll("_", "/")),
          (character) => character.charCodeAt(0),
        ).buffer;
      const readSubscription = () => {
        const stored = localStorage.getItem(keys.subscriptionKey);
        if (stored === null) {
          return null;
        }
        const { address, publicKey } = JSON.parse(stored) as {
          address: string;
          publicKey: string;
        };
        return buildSubscription(address, toBuffer(publicKey));
      };
      const pushManager = {
        getSubscription: async () => readSubscription(),
        subscribe: async (options: {
          applicationServerKey: string | Uint8Array;
        }) => {
          addStep("subscribe");
          const key = options.applicationServerKey;
          const publicKey =
            typeof key === "string" ? key : btoa(String.fromCharCode(...key));
          if (readSubscription() === null) {
            localStorage.setItem(
              keys.subscriptionKey,
              JSON.stringify({
                address: `https://fcm.googleapis.com/fcm/send/${crypto.randomUUID()}`,
                publicKey,
              }),
            );
          }
          return readSubscription();
        },
      };
      Object.defineProperty(ServiceWorkerContainer.prototype, "ready", {
        configurable: true,
        get: () => Promise.resolve({ pushManager }),
      });
      Object.defineProperty(window, "Notification", {
        configurable: true,
        value: {
          get permission() {
            return readSettings().permission ?? "default";
          },
          requestPermission: async () => {
            // After the first answer, a real browser shows no question again.
            const answeredPermission = readSettings().permission;
            if (answeredPermission !== undefined) {
              return answeredPermission;
            }
            // A browser such as Safari refuses a question outside a click.
            const isInClick = navigator.userActivation.isActive;
            addStep(isInClick ? "ask" : "ask_outside_a_click");
            const permission = readSettings().permissionAnswer ?? "granted";
            changeSettings({ permission });
            return permission;
          },
        },
      });
    },
    { settingsKey, subscriptionKey, stepsKey, browserKeys },
  );
}

/** Change what the fake browser does. The page must be open. */
export async function changeFakePush(
  page: Page,
  settings: FakePushSettings,
): Promise<void> {
  await page.evaluate(
    ({ key, changes }) => {
      const stored = JSON.parse(localStorage.getItem(key) ?? "{}") as object;
      localStorage.setItem(key, JSON.stringify({ ...stored, ...changes }));
    },
    { key: settingsKey, changes: settings },
  );
}

/** Give the address of the subscription in the browser, or null. */
export async function readBrowserAddress(page: Page): Promise<string | null> {
  const stored = await page.evaluate(
    (key) => localStorage.getItem(key),
    subscriptionKey,
  );
  return stored === null
    ? null
    : (JSON.parse(stored) as { address: string }).address;
}

/** Give the steps of the browser since the last call. */
export async function takeBrowserSteps(page: Page): Promise<string[]> {
  return page.evaluate((key) => {
    const steps = JSON.parse(localStorage.getItem(key) ?? "[]") as string[];
    localStorage.removeItem(key);
    return steps;
  }, stepsKey);
}

/** Make the last confirmation two days old, so the next start asks again. */
export async function makeMarkTwoDaysOld(page: Page): Promise<void> {
  await page.evaluate(() => {
    const mark = JSON.parse(localStorage.getItem("push-device") ?? "null") as {
      checkedAt: number;
    };
    mark.checkedAt -= 2 * 24 * 60 * 60 * 1000;
    localStorage.setItem("push-device", JSON.stringify(mark));
  });
}

/** Give the time of the last confirmation in the mark, or null without one. */
export async function readMarkTime(page: Page): Promise<number | null> {
  return page.evaluate(() => {
    const mark = JSON.parse(localStorage.getItem("push-device") ?? "null") as {
      checkedAt: number;
    } | null;
    return mark?.checkedAt ?? null;
  });
}

/** Build the session of the second user. */
export function buildSecondUserSession(): MockSupabaseSession {
  const session = buildMockSupabaseSession();
  const tokenParts = session.access_token.split(".");
  tokenParts[1] = Buffer.from(
    JSON.stringify({ sub: secondUserId, role: "authenticated", aal: "aal1" }),
  ).toString("base64url");
  return {
    ...session,
    access_token: tokenParts.join("."),
    refresh_token: "invented-second-refresh-token",
    user: {
      ...session.user,
      id: secondUserId,
      email: "second.user@example.test",
    },
  };
}

/** One saved device. */
type PushDeviceRow = {
  id: string;
  userId: string;
  address: string;
  description: string | null;
};

/** The push part of our API with its rules (API_DESIGN §4.3). */
export class PushDeviceServer {
  rows: PushDeviceRow[] = [];
  /** True when the server has no keys, so it refuses each new device. */
  isPushOff = false;
  private rowCount = 0;

  /** Save a device of a user. */
  addRow(userId: string, address: string, description: string | null): string {
    this.rowCount += 1;
    const id = `device-${this.rowCount}`;
    this.rows.push({ id, userId, address, description });
    return id;
  }

  /** Answer a request; undefined when it is not about push devices. */
  answer = (request: LocalRequest): LocalAnswer | undefined => {
    const { method, path, userId, body } = request;
    if (userId === null || !path.startsWith(pushDevicesPath)) {
      return undefined;
    }
    const toDevice = ({ id, description }: PushDeviceRow) => ({
      id,
      device_description: description,
      created_at: "2026-12-30T10:00:00Z",
    });
    if (method === "GET") {
      const ownRows = this.rows.filter((row) => row.userId === userId);
      return { status: 200, body: { items: ownRows.map(toDevice) } };
    }
    if (method === "DELETE") {
      const id = path.slice(pushDevicesPath.length + 1);
      const row = this.rows.find(
        (item) => item.id === id && item.userId === userId,
      );
      this.rows = this.rows.filter((item) => item !== row);
      return row === undefined
        ? buildErrorAnswer(404, "not_found")
        : { status: 204 };
    }
    if (this.isPushOff) {
      return buildErrorAnswer(503, "service_unavailable");
    }
    const { endpoint_url: address, device_description: description } = body as {
      endpoint_url: string;
      device_description: string | null;
    };
    const sameAddress = this.rows.find((row) => row.address === address);
    if (sameAddress?.userId === userId) {
      return { status: 200, body: toDevice(sameAddress) };
    }
    this.rows = this.rows.filter((row) => row !== sameAddress);
    this.addRow(userId, address, description);
    return { status: 201, body: toDevice(this.rows[this.rows.length - 1]) };
  };
}

/** Build the answer of an API error (API_DESIGN §3). */
function buildErrorAnswer(status: number, code: string): LocalAnswer {
  return {
    status,
    body: { type: "about:blank", title: "Invented E2E error", status, code },
  };
}
