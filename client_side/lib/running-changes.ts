/**
 * Knows which changes of the user are still on their way to the server
 * (SCREENS §2.3, T-464): every running mutation of TanStack Query, and the
 * upload of a letter, which has its own store. Before the app itself leaves a
 * page that still has its session, it waits for them. It is JavaScript memory
 * only, so it knows only this tab.
 */
import type { Mutation, MutationCache } from "@tanstack/react-query";

import { waitForSessionUpgrades } from "@/lib/session-upgrade";
import { waitAtMost } from "@/lib/time-limit";

/** The longest time that the app waits for running changes. */
export const changeWaitLimitInMilliseconds = 10_000;

/**
 * The longest time that the app waits for an upload. Each step of an upload
 * has its own limit (`uploadStepTimeLimitMilliseconds`, and the looks for the
 * letter after it), together a little more than five minutes. So only a step
 * that never ends reaches this one.
 */
export const uploadWaitLimitInMilliseconds = 360_000;

/** The `meta` of a mutation that changes nothing for the user on the server. */
export const noChangeMeta = { isChange: false } as const;

// The running uploads; each one gives true when the server has the letter.
const runningUploads = new Set<Promise<boolean>>();

/**
 * Remember an upload until it ends.
 *
 * @param upload - Gives true when the server has the letter. It must not
 *   throw.
 */
export async function trackUpload(upload: Promise<boolean>): Promise<void> {
  runningUploads.add(upload);
  try {
    await upload;
  } finally {
    runningUploads.delete(upload);
  }
}

/**
 * Tell whether a mutation changes something for the user on the server.
 *
 * @param mutation - The mutation.
 * @returns False only with `noChangeMeta`, so a new mutation counts.
 */
export function isChangeMutation({ meta }: Pick<Mutation, "meta">): boolean {
  return meta?.isChange !== noChangeMeta.isChange;
}

/** Tell whether a mutation that changes something still runs. */
function hasRunningMutation(mutationCache: MutationCache): boolean {
  return mutationCache
    .getAll()
    .some(
      (mutation) =>
        mutation.state.status === "pending" && isChangeMutation(mutation),
    );
}

/** Wait until no mutation changes anything any more, or until the limit. */
async function waitForMutations(mutationCache: MutationCache): Promise<void> {
  let stopWatching = () => {};
  const mutationsEnd = new Promise<void>((resolve) => {
    const resolveAtTheEnd = () => {
      if (!hasRunningMutation(mutationCache)) {
        resolve();
      }
    };
    stopWatching = mutationCache.subscribe(resolveAtTheEnd);
    resolveAtTheEnd();
  });
  try {
    await waitAtMost(
      Promise.all([mutationsEnd, waitForSessionUpgrades()]),
      changeWaitLimitInMilliseconds,
    );
  } finally {
    stopWatching();
  }
}

/**
 * Tell whether a change of the user is still on its way.
 *
 * @param mutationCache - The mutation cache of the app.
 * @returns True while a mutation or an upload runs.
 */
export function hasRunningChange(mutationCache: MutationCache): boolean {
  return runningUploads.size > 0 || hasRunningMutation(mutationCache);
}

/**
 * Wait for the running changes: at most 10 seconds for a mutation, and longer
 * for an upload, because its files would be lost.
 *
 * @param mutationCache - The mutation cache of the app.
 * @returns False when an upload ended without a letter on the server, or did
 *   not end in time.
 */
export async function waitForRunningChanges(
  mutationCache: MutationCache,
): Promise<boolean> {
  const uploadsAtTheStart = [...runningUploads];
  await waitForMutations(mutationCache);
  // An upload can also start while the app waits for a mutation.
  const uploadResults = await waitAtMost(
    Promise.all([...uploadsAtTheStart, ...runningUploads]),
    uploadWaitLimitInMilliseconds,
  );
  return uploadResults?.every((hasArrived) => hasArrived) ?? false;
}
