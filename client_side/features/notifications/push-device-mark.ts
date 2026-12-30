/**
 * A small mark in the browser storage: who turned push messages on in this
 * browser (TASKS T-323). On a shared device it is the only way to tell that a
 * subscription belongs to the person before. It never holds the address or a
 * key of the subscription.
 */

const markStorageKey = "push-device";

/** The mark of this browser. */
export type PushDeviceMark = {
  /**
   * `turning_on` while the steps run, `on` after them. `ended` means that the
   * subscription must go: the user left, but the browser may still have it.
   */
  state: "turning_on" | "on" | "ended";
  /** Tells one turning on from another one, also of another tab. */
  attemptId: string;
  /** The user who turned push on. */
  userId: string;
  /** The id of the subscription on the server, when there is one. */
  subscriptionId: string | null;
  /**
   * A SHA-256 value of the address and the keys. It only shows that they have
   * changed; nobody can read them from it.
   */
  fingerprint: string | null;
  /** When the server last confirmed the subscription, in milliseconds. */
  checkedAt: number;
};

// The other parts of this tab; the `storage` event reaches only other tabs.
const markListeners = new Set<() => void>();

function tellMarkListeners(): void {
  for (const listener of markListeners) {
    listener();
  }
}

/** Tell whether a value is a text or null. */
function isTextOrNull(value: unknown): boolean {
  return value === null || typeof value === "string";
}

/** Check a value that comes from the storage. */
function isPushDeviceMark(content: unknown): content is PushDeviceMark {
  const mark = content as Partial<PushDeviceMark> | null;
  return (
    typeof mark === "object" &&
    mark !== null &&
    ["turning_on", "on", "ended"].includes(mark.state ?? "") &&
    typeof mark.attemptId === "string" &&
    typeof mark.userId === "string" &&
    isTextOrNull(mark.subscriptionId) &&
    isTextOrNull(mark.fingerprint) &&
    typeof mark.checkedAt === "number"
  );
}

/**
 * Read the mark as it is stored. React compares this text to see a change.
 *
 * @returns The text, or null without a mark or without a storage.
 */
export function readPushDeviceMarkText(): string | null {
  try {
    return window.localStorage.getItem(markStorageKey);
  } catch {
    return null;
  }
}

/**
 * Turn the stored text into the mark.
 *
 * @param markText - The text of `readPushDeviceMarkText`.
 * @returns The mark; null also for a broken one, which then counts as unknown.
 */
export function parsePushDeviceMark(
  markText: string | null,
): PushDeviceMark | null {
  try {
    const content: unknown = JSON.parse(markText ?? "null");
    return isPushDeviceMark(content) ? content : null;
  } catch {
    return null;
  }
}

/** Read the mark of now, also one that another tab has just written. */
export function readPushDeviceMark(): PushDeviceMark | null {
  return parsePushDeviceMark(readPushDeviceMarkText());
}

/**
 * Save the mark.
 *
 * @param mark - The new mark.
 * @throws Error when the browser storage refuses it.
 */
export function writePushDeviceMark(mark: PushDeviceMark): void {
  window.localStorage.setItem(markStorageKey, JSON.stringify(mark));
  tellMarkListeners();
}

/** Remove the mark. A storage that refuses it keeps it for the next start. */
export function removePushDeviceMark(): void {
  try {
    window.localStorage.removeItem(markStorageKey);
  } catch {
    // The next start of the app reads the mark again.
  }
  tellMarkListeners();
}

/**
 * Tell whether the stored mark is still the one of this attempt.
 *
 * @param attemptId - The attempt.
 * @param state - The state that it must have.
 * @returns False after a logout, or when another tab has started again.
 */
export function isMarkOfAttempt(
  attemptId: string,
  state: PushDeviceMark["state"],
): boolean {
  const mark = readPushDeviceMark();
  return mark?.attemptId === attemptId && mark.state === state;
}

/**
 * Hear about each change of the mark, of this tab and of the others.
 *
 * @param listener - Called after a change.
 * @returns A function that stops listening.
 */
export function subscribeToPushDeviceMark(listener: () => void): () => void {
  markListeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    markListeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}
