/**
 * Push messages on this browser: turn on, turn off, leave, and the check at
 * the start of the app (PRD N-02, P-03; TASKS T-323). A browser has only one
 * subscription, whoever is logged in. So these steps make sure that a message
 * never reaches the next person on a shared device:
 *
 * - The mark says who turned push on. A subscription without a fitting mark is
 *   removed from the browser and never given to another user.
 * - A logout removes the subscription here and on the server at once. When both
 *   get lost, the mark `ended` stays, and the next start removes it.
 *
 * All steps of all tabs run one after the other; only a logout waits for
 * nobody. So each step looks at the mark again after every waiting.
 */
import { describeDevice } from "@/features/notifications/device-description";
import {
  createBrowserSubscription,
  createFingerprint,
  hasOtherServerKey,
  PushBrowserError,
  readBrowserSubscription,
  readSubscriptionValues,
  removeBrowserSubscription,
} from "@/features/notifications/push-browser";
import {
  isMarkOfAttempt,
  readPushDeviceMark,
  removePushDeviceMark,
  writePushDeviceMark,
  type PushDeviceMark,
} from "@/features/notifications/push-device-mark";
import {
  deletePushDevice,
  deletePushDeviceWhileLeaving,
  isDeviceGoneError,
  requestPushDevices,
  savePushDevice,
} from "@/features/notifications/push-subscription-requests";
import { readStoredSession } from "@/lib/session-storage";

/** Gives the access token at the moment of a request. */
type AccessTokenReader = () => Promise<string>;

/** The time after which the app asks the server again. */
export const recheckAfterMilliseconds = 24 * 60 * 60 * 1000;

const pushDeviceLockName = "push-device";

/** Run steps while no other tab changes the push device. */
async function runAlone<Result>(steps: () => Promise<Result>): Promise<Result> {
  // Every browser with push has locks; without them the steps still run.
  if (!("locks" in navigator)) {
    return steps();
  }
  return navigator.locks.request(pushDeviceLockName, steps);
}

/** Tell whether the browser still holds a session of this user. */
function isUserStillHere(userId: string): boolean {
  return readStoredSession()?.user.id === userId;
}

/** Mark the subscription as one that must go. */
function markAsEnded(mark: PushDeviceMark): void {
  try {
    writePushDeviceMark({ ...mark, state: "ended" });
  } catch {
    // The steps after this one still remove the subscription.
  }
}

/**
 * Remove the subscription from the browser, and then its mark. When the
 * browser does not do it, the mark stays for the next start.
 */
async function removeFromBrowser(mark: PushDeviceMark | null): Promise<void> {
  if (mark !== null) {
    markAsEnded(mark);
  }
  const isGone = await removeBrowserSubscription();
  if (isGone && readPushDeviceMark()?.attemptId === mark?.attemptId) {
    removePushDeviceMark();
  }
}

/** Remove a subscription that came after its time limit, unless it is used. */
async function removeLateSubscription(
  subscription: PushSubscription,
): Promise<void> {
  await runAlone(async () => {
    const mark = readPushDeviceMark();
    const fingerprint = await createFingerprint(
      readSubscriptionValues(subscription),
    );
    if (mark?.state !== "on" || mark.fingerprint !== fingerprint) {
      await subscription.unsubscribe();
    }
  });
}

/** Delete a row of the server without waiting and without an error. */
function deleteInBackground(accessToken: string, subscriptionId: string): void {
  deletePushDevice(accessToken, subscriptionId).catch(() => {
    // The push service tells the server at the next message.
  });
}

/** What the steps for turning on need. */
export type TurnOnOptions = {
  userId: string;
  publicKey: string;
  getAccessToken: AccessTokenReader;
};

/**
 * Turn push on for this browser. Call it only after the user has allowed
 * messages. It always makes a new subscription, so an old one of another
 * person is never used again.
 *
 * @param options - The user, the public key and the token reader.
 * @throws ApiError when the server refused it, PushBrowserError or an error of
 *   the browser otherwise. The new subscription is then removed again.
 */
export async function turnOnPushDevice({
  userId,
  publicKey,
  getAccessToken,
}: TurnOnOptions): Promise<void> {
  await runAlone(async () => {
    const oldMark = readPushDeviceMark();
    const oldSubscriptionId =
      oldMark?.userId === userId ? oldMark.subscriptionId : null;
    const mark: PushDeviceMark = {
      state: "turning_on",
      attemptId: crypto.randomUUID(),
      userId,
      subscriptionId: oldSubscriptionId,
      fingerprint: null,
      checkedAt: 0,
    };

    /** Stop when the user has left while a step was running. */
    function stopWhenUserLeft() {
      if (
        !isMarkOfAttempt(mark.attemptId, "turning_on") ||
        !isUserStillHere(userId)
      ) {
        throw new PushBrowserError();
      }
    }

    // The mark comes first. Without a storage the app could not tell later
    // whose subscription this is, so push stays off there.
    writePushDeviceMark(mark);
    try {
      // When the old one stays, the browser either gives it again, and the
      // server moves it to this user, or it refuses the new one.
      await removeBrowserSubscription();
      stopWhenUserLeft();
      const subscription = await createBrowserSubscription(
        publicKey,
        (lateSubscription) => {
          removeLateSubscription(lateSubscription).catch(() => undefined);
        },
      );
      stopWhenUserLeft();
      const values = readSubscriptionValues(subscription);
      const fingerprint = await createFingerprint(values);
      const accessToken = await getAccessToken();
      stopWhenUserLeft();
      const device = await savePushDevice(
        accessToken,
        values,
        describeDevice(navigator),
      );
      try {
        stopWhenUserLeft();
        writePushDeviceMark({
          ...mark,
          state: "on",
          subscriptionId: device.id,
          fingerprint,
          checkedAt: Date.now(),
        });
      } catch (markError) {
        deleteInBackground(accessToken, device.id);
        throw markError;
      }
      if (oldSubscriptionId !== null && oldSubscriptionId !== device.id) {
        deleteInBackground(accessToken, oldSubscriptionId);
      }
    } catch (turnOnError) {
      await removeFromBrowser(mark);
      throw turnOnError;
    }
  });
}

/**
 * Turn push off for this browser, here and on the server at once. One of both
 * is enough: then no message shows here any more.
 *
 * @param userId - The logged-in user.
 * @param getAccessToken - Gives the token.
 * @throws The error of the server when neither of them worked. Push is then
 *   still on.
 */
export async function turnOffPushDevice(
  userId: string,
  getAccessToken: AccessTokenReader,
): Promise<void> {
  await runAlone(async () => {
    const mark = readPushDeviceMark();
    if (mark === null || mark.userId !== userId) {
      await removeFromBrowser(mark);
      return;
    }

    /** Delete the row; a row that is gone already is fine too. */
    async function deleteOnServer(): Promise<unknown> {
      if (mark === null || mark.subscriptionId === null) {
        return null;
      }
      try {
        await deletePushDevice(await getAccessToken(), mark.subscriptionId);
        return null;
      } catch (deleteError) {
        return isDeviceGoneError(deleteError) ? null : deleteError;
      }
    }

    const [, serverError] = await Promise.all([
      removeFromBrowser(mark),
      deleteOnServer(),
    ]);
    const isStillInBrowser = isMarkOfAttempt(mark.attemptId, "ended");
    if (isStillInBrowser && serverError !== null && isUserStillHere(userId)) {
      writePushDeviceMark(mark);
      throw serverError;
    }
  });
}

/**
 * Take push away from this browser at a logout or after a deleted account.
 * Everything starts at once, and nothing waits for it. The next start of the
 * app repeats what did not work, because the mark says `ended` until then.
 */
export function leavePushDevice(): void {
  const mark = readPushDeviceMark();
  const session = readStoredSession();
  // With a new attempt, no step that still runs can set this mark back.
  void removeFromBrowser(
    mark === null ? null : { ...mark, attemptId: crypto.randomUUID() },
  );
  if (
    mark !== null &&
    mark.subscriptionId !== null &&
    mark.userId === session?.user.id &&
    session.expires_at * 1000 > Date.now()
  ) {
    deletePushDeviceWhileLeaving(session.access_token, mark.subscriptionId);
  }
}

/** What the check at the start needs. */
export type PushDeviceCheckOptions = {
  /** The logged-in user, or null when nobody is logged in. */
  userId: string | null;
  /** The public key of our server, or null when push is off. */
  publicKey: string | null;
  getAccessToken: AccessTokenReader;
};

/** Tell whether the server should confirm the subscription again. */
function isRecheckDue(mark: PushDeviceMark, fingerprint: string): boolean {
  const age = Date.now() - mark.checkedAt;
  // A time in the future comes from a clock that was wrong.
  return (
    mark.fingerprint !== fingerprint ||
    age > recheckAfterMilliseconds ||
    age < 0
  );
}

/** Send the subscription of this user again. */
async function confirmOnServer(
  mark: PushDeviceMark,
  subscription: PushSubscription,
  getAccessToken: AccessTokenReader,
): Promise<void> {
  const values = readSubscriptionValues(subscription);
  const fingerprint = await createFingerprint(values);
  if (!isRecheckDue(mark, fingerprint)) {
    return;
  }

  /** Tell whether the user is still here, with the same subscription. */
  const isStillOn = () =>
    isMarkOfAttempt(mark.attemptId, "on") && isUserStillHere(mark.userId);

  // A device that the user removed elsewhere must not come back.
  const accessToken = await getAccessToken();
  const { items } = await requestPushDevices(accessToken);
  if (!isStillOn()) {
    return;
  }
  if (!items.some(({ id }) => id === mark.subscriptionId)) {
    await removeFromBrowser(mark);
    return;
  }

  const device = await savePushDevice(
    accessToken,
    values,
    describeDevice(navigator),
  );
  // The user left while the request ran.
  if (!isStillOn()) {
    deleteInBackground(accessToken, device.id);
    return;
  }

  // Another id for the same address: the row was removed since the list came.
  // For a new address the row of the old one goes; when it is gone already, it
  // was removed too.
  let wasRemovedElsewhere = false;
  if (device.id !== mark.subscriptionId && mark.subscriptionId !== null) {
    wasRemovedElsewhere = fingerprint === mark.fingerprint;
    if (!wasRemovedElsewhere) {
      wasRemovedElsewhere = await deletePushDevice(
        accessToken,
        mark.subscriptionId,
      ).then(() => false, isDeviceGoneError);
    }
  }
  if (wasRemovedElsewhere) {
    deleteInBackground(accessToken, device.id);
    await removeFromBrowser(mark);
    return;
  }
  if (isStillOn()) {
    writePushDeviceMark({
      ...mark,
      subscriptionId: device.id,
      fingerprint,
      checkedAt: Date.now(),
    });
  }
}

/** The steps of `checkPushDevice`; an error ends them. */
async function runCheck({
  userId,
  publicKey,
  getAccessToken,
}: PushDeviceCheckOptions): Promise<void> {
  const mark = readPushDeviceMark();
  // The session ended without a logout: the same user may come back.
  if (userId === null && mark?.state === "on") {
    return;
  }
  const subscription = await readBrowserSubscription();
  if (mark === null || mark.state !== "on" || mark.userId !== userId) {
    if (subscription !== null) {
      await removeFromBrowser(mark);
    } else if (mark !== null && readPushDeviceMark()?.attemptId === mark.attemptId) {
      removePushDeviceMark();
    }
    return;
  }

  // The browser has dropped it, for example with the permission.
  if (subscription === null) {
    removePushDeviceMark();
    if (mark.subscriptionId !== null) {
      deleteInBackground(await getAccessToken(), mark.subscriptionId);
    }
    return;
  }
  // Only a click of the user makes a subscription for a new key.
  if (publicKey === null || hasOtherServerKey(subscription, publicKey)) {
    return;
  }
  await confirmOnServer(mark, subscription, getAccessToken);
}

/**
 * Check the push device at the start of the app. It never asks for a
 * permission and never shows or throws an error; the next page load tries
 * again.
 *
 * @param options - The user, the public key and the token reader.
 */
export async function checkPushDevice(
  options: PushDeviceCheckOptions,
): Promise<void> {
  try {
    await runAlone(() => runCheck(options));
  } catch {
    // Nothing to show: the user did not ask for this.
  }
}

/**
 * Remove the subscription from this browser after a list of the server has
 * shown that the user removed this device. It asks the server again first,
 * because a list can be older than a turning on in another tab. It never
 * throws.
 *
 * @param attemptId - The attempt of the mark that the list was compared with.
 * @param getAccessToken - Gives the token.
 */
export async function forgetRemovedPushDevice(
  attemptId: string,
  getAccessToken: AccessTokenReader,
): Promise<void> {
  try {
    await runAlone(async () => {
      const mark = readPushDeviceMark();
      if (mark === null || !isMarkOfAttempt(attemptId, "on")) {
        return;
      }
      const { items } = await requestPushDevices(await getAccessToken());
      if (
        !items.some(({ id }) => id === mark.subscriptionId) &&
        isMarkOfAttempt(attemptId, "on") &&
        isUserStillHere(mark.userId)
      ) {
        await removeFromBrowser(mark);
      }
    });
  } catch {
    // The next list or the next start of the app shows it again.
  }
}
