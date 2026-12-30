"use client";

import { useEffect, useRef } from "react";

import {
  getPushSupport,
  readVapidPublicKey,
} from "@/features/notifications/push-browser";
import {
  checkPushDevice,
  leavePushDevice,
} from "@/features/notifications/push-device";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { registerDeviceLeaveTask } from "@/lib/device-leave";

/**
 * Keeps the push messages of a shared device with the right person (TASKS
 * T-323): it removes them at a logout, and it checks once per page load whose
 * they are. Mount it once, inside AuthSessionProvider. It shows nothing.
 *
 * @returns Nothing; the component has no output.
 */
export function PushDeviceCheck(): null {
  const { status, user, getAccessToken } = useAuthSession();
  const userId = user?.id ?? null;
  // Nobody (null) and a user who logs in on the same page count separately.
  const checkedUserIdsRef = useRef(new Set<string | null>());

  useEffect(() => {
    if (getPushSupport() !== "supported") {
      return;
    }
    return registerDeviceLeaveTask(leavePushDevice);
  }, []);

  useEffect(() => {
    // Only a clear answer counts: a session that waits for its 2FA code or
    // for the network can still become the one of the same user.
    const isSessionKnown =
      status === "unauthenticated" ||
      (status === "authenticated" && userId !== null);
    if (
      !isSessionKnown ||
      getPushSupport() !== "supported" ||
      checkedUserIdsRef.current.has(userId)
    ) {
      return;
    }
    checkedUserIdsRef.current.add(userId);
    void checkPushDevice({
      userId,
      publicKey: readVapidPublicKey(),
      getAccessToken,
    });
  }, [status, userId, getAccessToken]);

  return null;
}
