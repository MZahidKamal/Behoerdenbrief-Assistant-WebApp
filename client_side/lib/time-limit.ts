/** Waiting with an end, for steps that a silent server could hold for ever. */

/**
 * Wait for a promise, but never longer than the limit. The step behind the
 * promise goes on; only the waiting ends.
 *
 * @param promise - The step.
 * @param limitInMilliseconds - The longest waiting time.
 * @returns The result, or undefined when the limit came first.
 * @throws The error of the step when it came before the limit.
 */
export async function waitAtMost<Result>(
  promise: Promise<Result>,
  limitInMilliseconds: number,
): Promise<Result | undefined> {
  let limitTimer: ReturnType<typeof setTimeout> | undefined;
  const limit = new Promise<undefined>((resolve) => {
    limitTimer = setTimeout(() => resolve(undefined), limitInMilliseconds);
  });
  try {
    return await Promise.race([promise, limit]);
  } finally {
    clearTimeout(limitTimer);
  }
}
