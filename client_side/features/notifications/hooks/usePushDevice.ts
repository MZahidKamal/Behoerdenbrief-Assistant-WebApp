/**
 * Hook with the push messages of this browser and the list of all devices
 * (SCREENS S-14; PRD N-02, P-03; TASKS T-323). The rules are in
 * `push-device.ts`; this hook only turns them into the state of the page.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import { useChangeNotificationSettings } from "@/features/notifications/hooks/useChangeNotificationSettings";
import {
  pushDeviceListQueryKey,
  usePushDeviceList,
} from "@/features/notifications/hooks/usePushDeviceList";
import {
  getPushSupport,
  hasOtherServerKey,
  readBrowserSubscription,
  readVapidPublicKey,
} from "@/features/notifications/push-browser";
import {
  forgetRemovedPushDevice,
  turnOffPushDevice,
  turnOnPushDevice,
} from "@/features/notifications/push-device";
import {
  parsePushDeviceMark,
  readPushDeviceMarkText,
  subscribeToPushDeviceMark,
} from "@/features/notifications/push-device-mark";
import {
  deletePushDevice,
  isDeviceGoneError,
  isPushOffError,
  type PushDeviceList,
} from "@/features/notifications/push-subscription-requests";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { waitAtMost } from "@/lib/time-limit";

/** What the card says about this browser. */
export type PushDeviceState =
  | "loading"
  | "unsupported"
  | "home_screen_needed"
  | "denied"
  | "server_off"
  | "on"
  | "renewal_needed"
  | "off";

/** How turning on has ended when nothing failed on the way to the server. */
export type TurnOnResult = "on" | "not_allowed" | "account_not_changed";

// The longest time to wait for the switch of the account.
const accountChangeLimitInMilliseconds = 20_000;

// What the browser says now. `isBroken`: its push functions do not answer.
type BrowserPushState = {
  /** The mark at the moment of reading; an older answer says nothing new. */
  markText: string | null;
  isDenied: boolean;
  isBroken: boolean;
  hasSubscription: boolean;
  hasOtherKey: boolean;
};

/** Ask the browser for its state; it never asks the user for anything. */
async function readBrowserPushState(
  markText: string | null,
  publicKey: string | null,
): Promise<BrowserPushState> {
  const isDenied = Notification.permission === "denied";
  try {
    const subscription = await readBrowserSubscription();
    return {
      markText,
      isDenied,
      isBroken: false,
      hasSubscription: subscription !== null,
      hasOtherKey:
        subscription !== null &&
        publicKey !== null &&
        hasOtherServerKey(subscription, publicKey),
    };
  } catch {
    return {
      markText,
      isDenied,
      isBroken: true,
      hasSubscription: false,
      hasOtherKey: false,
    };
  }
}

/**
 * Follow the state of the browser, also after its settings were changed.
 * `finishedActionCount`: each action can change it, a refused question too.
 */
function useBrowserPushState(
  markText: string | null,
  publicKey: string | null,
  isSupported: boolean,
  finishedActionCount: number,
): BrowserPushState | null {
  const [browserState, setBrowserState] = useState<BrowserPushState | null>(
    null,
  );
  useEffect(() => {
    if (!isSupported) {
      return;
    }
    let isCurrent = true;
    async function readState() {
      const newState = await readBrowserPushState(markText, publicKey);
      if (isCurrent) {
        setBrowserState(newState);
      }
    }
    // The user changes the permission outside of the page and comes back.
    const readStateAgain = () => void readState();
    readStateAgain();
    window.addEventListener("focus", readStateAgain);
    document.addEventListener("visibilitychange", readStateAgain);
    return () => {
      isCurrent = false;
      window.removeEventListener("focus", readStateAgain);
      document.removeEventListener("visibilitychange", readStateAgain);
    };
  }, [markText, publicKey, isSupported, finishedActionCount]);
  return browserState;
}

/**
 * Give the push state of this browser, the devices, and the actions.
 *
 * @returns `state`, `currentDeviceId` (null when this browser is not in the
 *   list), `listQuery`, the three mutations, and the functions `turnOn`,
 *   `turnOff` and `removeDevice`.
 */
export function usePushDevice() {
  const queryClient = useQueryClient();
  const { user, getAccessToken } = useAuthSession();
  const userId = user?.id ?? null;
  const listQuery = usePushDeviceList();
  const { mutateAsync: changeSettings } = useChangeNotificationSettings();

  const [support] = useState(getPushSupport);
  const [publicKey] = useState(readVapidPublicKey);
  const markText = useSyncExternalStore(
    subscribeToPushDeviceMark,
    readPushDeviceMarkText,
    () => null,
  );
  const mark = useMemo(() => parsePushDeviceMark(markText), [markText]);
  const [finishedActionCount, setFinishedActionCount] = useState(0);
  const browserState = useBrowserPushState(
    markText,
    publicKey,
    support === "supported",
    finishedActionCount,
  );

  const ownMark = mark?.state === "on" && mark.userId === userId ? mark : null;
  const list = listQuery.data;
  // A list from before the last confirmation says nothing about this device.
  const isRemovedElsewhere =
    ownMark !== null &&
    list !== undefined &&
    listQuery.dataUpdatedAt >= ownMark.checkedAt &&
    !list.items.some(({ id }) => id === ownMark.subscriptionId);
  const removedAttemptId = isRemovedElsewhere ? ownMark.attemptId : null;

  // Another tab has turned push on or off, so its list is new too.
  useEffect(() => {
    void queryClient.invalidateQueries({ queryKey: pushDeviceListQueryKey });
  }, [markText, queryClient]);

  useEffect(() => {
    if (removedAttemptId !== null) {
      void forgetRemovedPushDevice(removedAttemptId, getAccessToken);
    }
  }, [removedAttemptId, getAccessToken]);

  // Stops a second click before the next render.
  const isRunningRef = useRef(false);

  /** End an action. The list loads again: it can be wrong after an error. */
  function finishAction() {
    isRunningRef.current = false;
    setFinishedActionCount((count) => count + 1);
    void queryClient.invalidateQueries({ queryKey: pushDeviceListQueryKey });
  }

  const turnOnMutation = useMutation({
    mutationFn: async (
      permissionRequest: Promise<NotificationPermission>,
    ): Promise<TurnOnResult> => {
      if ((await permissionRequest) !== "granted") {
        return "not_allowed";
      }
      // The button shows only with a user and a key.
      if (userId === null || publicKey === null) {
        return "not_allowed";
      }
      await turnOnPushDevice({ userId, publicKey, getAccessToken });

      const ownAccount =
        queryClient.getQueryData<OwnAccount>(ownAccountQueryKey);
      if (ownAccount?.notification_settings.reminder_push_enabled !== false) {
        return "on";
      }
      // The device stays on when only this last step fails.
      const isAccountChanged = await waitAtMost(
        changeSettings({ reminder_push_enabled: true }).then(
          () => true,
          () => false,
        ),
        accountChangeLimitInMilliseconds,
      );
      return isAccountChanged === true ? "on" : "account_not_changed";
    },
    onSettled: finishAction,
  });

  const turnOffMutation = useMutation({
    mutationFn: async (): Promise<void> => {
      if (userId !== null) {
        await turnOffPushDevice(userId, getAccessToken);
      }
    },
    onSettled: finishAction,
  });

  const removeMutation = useMutation({
    mutationFn: async (subscriptionId: string): Promise<void> => {
      try {
        await deletePushDevice(await getAccessToken(), subscriptionId);
      } catch (removeError) {
        if (!isDeviceGoneError(removeError)) {
          throw removeError;
        }
      }
      // An older `GET` could end later and bring the device back.
      await queryClient.cancelQueries({ queryKey: pushDeviceListQueryKey });
      queryClient.setQueryData<PushDeviceList>(
        pushDeviceListQueryKey,
        (oldList) =>
          oldList && {
            items: oldList.items.filter(({ id }) => id !== subscriptionId),
          },
      );
    },
    onSettled: finishAction,
  });

  /** Give the state from what the browser, the mark and the server say. */
  function getState(): PushDeviceState {
    if (support !== "supported") {
      return support;
    }
    if (publicKey === null || isPushOffError(turnOnMutation.error)) {
      return "server_off";
    }
    if (browserState === null) {
      return "loading";
    }
    if (browserState.isBroken) {
      return "unsupported";
    }
    if (browserState.isDenied) {
      return "denied";
    }
    // Right after a change of the mark, the browser has not answered yet.
    const isAnswerOld = browserState.markText !== markText;
    if (
      ownMark === null ||
      isRemovedElsewhere ||
      (!browserState.hasSubscription && !isAnswerOld)
    ) {
      return "off";
    }
    return browserState.hasOtherKey && !isAnswerOld ? "renewal_needed" : "on";
  }

  /** Begin an action and forget the results of the ones before. */
  function beginAction() {
    isRunningRef.current = true;
    // A server without push stays known until the page loads again.
    if (!isPushOffError(turnOnMutation.error)) {
      turnOnMutation.reset();
    }
    turnOffMutation.reset();
    removeMutation.reset();
  }

  /** Turn push on. Call it directly in the click and nowhere else. */
  function turnOn() {
    if (isRunningRef.current) {
      return;
    }
    // First of all: Safari shows its question only directly in the click.
    const permissionRequest = Notification.requestPermission();
    beginAction();
    turnOnMutation.mutate(permissionRequest);
  }

  /** Turn push off on this browser. */
  function turnOff() {
    if (!isRunningRef.current) {
      beginAction();
      turnOffMutation.mutate();
    }
  }

  const currentDeviceId = ownMark?.subscriptionId ?? null;

  /** Remove a device; this browser is turned off completely. */
  function removeDevice(subscriptionId: string) {
    if (subscriptionId === currentDeviceId) {
      turnOff();
    } else if (!isRunningRef.current) {
      beginAction();
      removeMutation.mutate(subscriptionId);
    }
  }

  return {
    state: getState(),
    currentDeviceId,
    listQuery,
    turnOnMutation,
    turnOffMutation,
    removeMutation,
    turnOn,
    turnOff,
    removeDevice,
  };
}
