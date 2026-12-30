/**
 * A fake of the push functions of the browser and of the push part of our API
 * (API_DESIGN §4.3), for the unit and component tests of TASKS T-323. Like a
 * real browser it has one subscription, whoever is logged in.
 */
import { vi } from "vitest";

import type { PushDevice } from "@/features/notifications/push-subscription-requests";
import { createSessionStorage } from "@/lib/session-storage";
import { buildApiError } from "@/tests/support/api-error";
import { inventedPublicKey } from "@/tests/support/invented-push-key";

export { inventedPublicKey };

/** An invented public key of another server. */
export const otherInventedPublicKey = `BB${"A".repeat(84)}A`;

export const firstUserId = "11111111-1111-4111-8111-111111111111";
export const secondUserId = "22222222-2222-4222-8222-222222222222";

/** The key of the mark in the browser storage. */
export const markStorageKey = "push-device";

const sessionStorageKey = "invented-session";

/** How a step of the fake browser ends. */
export type StepMode = "works" | "throws" | "silent";

/** The token of a user; the fake server reads the user from it. */
export function buildAccessToken(userId: string): string {
  return `token-of-${userId}`;
}

/** Log a user in: the session is in the storage, as after a real login. */
export function storeSession(userId: string, lifetimeInSeconds = 3600): void {
  createSessionStorage(sessionStorageKey);
  window.localStorage.setItem(
    sessionStorageKey,
    JSON.stringify({
      access_token: buildAccessToken(userId),
      refresh_token: "invented-refresh-token",
      expires_at: Math.floor(Date.now() / 1000) + lifetimeInSeconds,
      user: { id: userId },
    }),
  );
}

/** End the session without a logout. */
export function removeSession(): void {
  window.localStorage.removeItem(sessionStorageKey);
}

/** Turn a base64url text into bytes. */
function toBytes(text: string): Uint8Array<ArrayBuffer> {
  const base64Text = text.replaceAll("-", "+").replaceAll("_", "/");
  return Uint8Array.from(atob(base64Text), (character) =>
    character.charCodeAt(0),
  );
}

/** The fake browser; a test changes its fields. */
export class FakePushBrowser {
  subscription: PushSubscription | null = null;
  permission: NotificationPermission = "default";
  /** What the user answers to the question of the browser. */
  permissionAnswer: NotificationPermission = "granted";
  getSubscriptionMode: StepMode = "works";
  subscribeMode: StepMode = "works";
  unsubscribeMode: StepMode = "works";
  /** The order of the steps, for example `ask`, `subscribe`. */
  readonly steps: string[] = [];
  /** The options of each `subscribe`. */
  readonly subscribeOptions: PushSubscriptionOptionsInit[] = [];
  private subscriptionCount = 0;
  private finishSilentSubscribe: (() => void) | null = null;

  /** Create a subscription without a call of `subscribe`. */
  makeSubscription(publicKey = inventedPublicKey): PushSubscription {
    this.subscriptionCount += 1;
    const number = this.subscriptionCount;
    const values = {
      endpoint: `https://fcm.googleapis.com/fcm/send/invented-${number}`,
      keys: { p256dh: `public-${number}`, auth: `secret-${number}` },
    };
    const subscription = {
      endpoint: values.endpoint,
      options: {
        applicationServerKey: toBytes(publicKey).buffer,
        userVisibleOnly: true,
      },
      toJSON: () => values,
      unsubscribe: async () => {
        this.steps.push("unsubscribe");
        await this.runMode(this.unsubscribeMode);
        if (this.subscription === subscription) {
          this.subscription = null;
        }
        return true;
      },
    } as unknown as PushSubscription;
    this.subscription = subscription;
    return subscription;
  }

  /** Change a key, as a browser may do by itself. */
  changeKeys(): void {
    const values = {
      endpoint: this.subscription?.endpoint,
      keys: { p256dh: "changed-public", auth: "changed-secret" },
    };
    Object.assign(this.subscription as object, { toJSON: () => values });
  }

  /** Let a silent `subscribe` end now, long after its time limit. */
  async answerLate(): Promise<void> {
    this.finishSilentSubscribe?.();
    await Promise.resolve();
  }

  private async runMode(mode: StepMode): Promise<void> {
    if (mode === "throws") {
      throw new DOMException("Invented browser error", "AbortError");
    }
    if (mode === "silent") {
      await new Promise(() => undefined);
    }
  }

  /** Put the fake into the page. `vi.unstubAllGlobals` takes it away. */
  install(): void {
    const pushManager = {
      getSubscription: async () => {
        await this.runMode(this.getSubscriptionMode);
        return this.subscription;
      },
      subscribe: async (options: PushSubscriptionOptionsInit) => {
        this.steps.push("subscribe");
        this.subscribeOptions.push(options);
        if (this.subscribeMode === "silent") {
          await new Promise<void>((resolve) => {
            this.finishSilentSubscribe = resolve;
          });
        } else {
          await this.runMode(this.subscribeMode);
        }
        return this.subscription ?? this.makeSubscription();
      },
    };
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: { ready: Promise.resolve({ pushManager }) },
    });
    vi.stubGlobal("PushManager", class {});
    const readPermission = () => this.permission;
    vi.stubGlobal("Notification", {
      get permission() {
        return readPermission();
      },
      requestPermission: async () => {
        this.steps.push("ask");
        this.permission = this.permissionAnswer;
        return this.permissionAnswer;
      },
    });
  }

  /** Take the parts away that `vi.unstubAllGlobals` does not know. */
  uninstall(): void {
    Reflect.deleteProperty(navigator, "serviceWorker");
    Reflect.deleteProperty(navigator, "locks");
  }
}

/** One row of `push_subscriptions` in the fake server. */
type ServerRow = PushDevice & {
  userId: string;
  endpointUrl: string;
};

/** What `requestApi` gets; only the parts that the fake needs. */
type SentOptions = {
  method: string;
  accessToken?: string;
  signal?: AbortSignal;
  keepalive?: boolean;
  body?: { endpoint_url: string; device_description?: string | null };
  pathParameters?: { push_subscription_id: string };
};

/** The push part of the fake API; use `answer` for `requestApi`. */
export class FakePushServer {
  rows: ServerRow[] = [];
  /** Each request as method and user, for example `POST` of the first user. */
  readonly requests: { method: string; userId: string; id?: string }[] = [];
  readonly sentOptions: SentOptions[] = [];
  /** An error for a method, by its name. */
  errors: Partial<Record<string, Error>> = {};
  /** The methods that never get an answer. */
  silentMethods: string[] = [];
  /** Runs when the server has worked on a request, before its answer. */
  beforeAnswer: (method: string) => void | Promise<void> = () => undefined;
  private rowCount = 0;

  /** Save a device without a request. */
  addRow(userId: string, changes: Partial<ServerRow> = {}): ServerRow {
    this.rowCount += 1;
    const row: ServerRow = {
      id: `device-${this.rowCount}`,
      device_description: "Firefox on Linux",
      created_at: "2026-12-30T10:00:00Z",
      userId,
      endpointUrl: `https://fcm.googleapis.com/fcm/send/other-${this.rowCount}`,
      ...changes,
    };
    this.rows.push(row);
    return row;
  }

  /** Give the users who get a message that is sent to this address. */
  getUsersOf(endpointUrl: string | undefined): string[] {
    return this.rows
      .filter((row) => row.endpointUrl === endpointUrl)
      .map((row) => row.userId);
  }

  /** Answer a request like our API. */
  answer = async (path: string, options: SentOptions): Promise<unknown> => {
    if (!path.startsWith("/api/v1/me/push-subscriptions")) {
      throw new Error(`The fake server does not know ${path}.`);
    }
    const userId = (options.accessToken ?? "").replace("token-of-", "");
    const { method, body, pathParameters, signal } = options;
    const id = pathParameters?.push_subscription_id;
    this.requests.push({ method, userId, ...(id === undefined ? {} : { id }) });
    this.sentOptions.push(options);
    if (this.silentMethods.includes(method)) {
      await new Promise((_resolve, reject) => {
        signal?.addEventListener("abort", () => reject(signal.reason));
      });
    }
    const error = this.errors[method];
    if (error !== undefined) {
      throw error;
    }
    const result = this.work(method, userId, body, id);
    await this.beforeAnswer(method);
    return result;
  };

  private work(
    method: string,
    userId: string,
    body: SentOptions["body"],
    id: string | undefined,
  ): unknown {
    const toDevice = ({ id, device_description, created_at }: ServerRow) => ({
      id,
      device_description,
      created_at,
    });
    if (method === "GET") {
      const ownRows = this.rows.filter((row) => row.userId === userId);
      return { items: ownRows.map(toDevice) };
    }
    if (method === "DELETE") {
      const isKnown = this.rows.some(
        (row) => row.id === id && row.userId === userId,
      );
      if (!isKnown) {
        throw buildApiError(404, "not_found");
      }
      this.rows = this.rows.filter((row) => row.id !== id);
      return undefined;
    }
    const endpointUrl = body?.endpoint_url ?? "";
    const sameAddress = this.rows.find((row) => row.endpointUrl === endpointUrl);
    if (sameAddress?.userId === userId) {
      return toDevice(sameAddress);
    }
    // The address moves to this user.
    this.rows = this.rows.filter((row) => row !== sameAddress);
    return toDevice(
      this.addRow(userId, {
        endpointUrl,
        device_description: body?.device_description ?? null,
      }),
    );
  }
}
