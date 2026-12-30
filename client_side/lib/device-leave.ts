/**
 * What happens when a user leaves this browser on purpose: after the Logout
 * button, or when the account was deleted. A session that only ended (a `401`,
 * an old login) does not count, because the same user comes back (TASKS
 * T-323). The clean-up of `session-data-cleanup.ts` runs in all these cases.
 */

const deviceLeaveTasks = new Set<() => void>();

/**
 * Add a task for this moment. A feature calls this once.
 *
 * @param task - Starts its work and returns at once, because nothing waits
 *   for it. The session is still in the browser. It must not throw.
 * @returns A function that takes the task away again.
 */
export function registerDeviceLeaveTask(task: () => void): () => void {
  deviceLeaveTasks.add(task);
  return () => {
    deviceLeaveTasks.delete(task);
  };
}

/** Start all tasks. Call it directly before `endBrowserSession`. */
export function runDeviceLeaveTasks(): void {
  for (const task of deviceLeaveTasks) {
    task();
  }
}
