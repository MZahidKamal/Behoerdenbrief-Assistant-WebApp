/**
 * Remembers which steps are lifting the session to level `aal2` right now
 * (SECURITY §4.1, MEMORY D-211): the check of a 2FA code, and a password
 * change, which logs in again first. An older request can get
 * `403 mfa_required` in that moment, and nobody may be logged out for it.
 * It is JavaScript memory only, so it knows only the steps of this tab.
 */

// The running steps; a step can run inside another one.
const runningSessionUpgrades = new Set<Promise<unknown>>();

/**
 * Run a step that lifts the session, and remember it until it ends.
 *
 * @param upgradeSession - The step.
 * @returns The result of the step; its error is thrown again.
 */
export async function runSessionUpgrade<Result>(
  upgradeSession: () => Promise<Result>,
): Promise<Result> {
  const runningUpgrade = upgradeSession();
  runningSessionUpgrades.add(runningUpgrade);
  try {
    return await runningUpgrade;
  } finally {
    runningSessionUpgrades.delete(runningUpgrade);
  }
}

/**
 * Wait until no step lifts the session anymore, also when a step fails.
 *
 * @returns A promise that resolves at once when nothing runs.
 */
export async function waitForSessionUpgrades(): Promise<void> {
  while (runningSessionUpgrades.size > 0) {
    await Promise.allSettled(runningSessionUpgrades);
  }
}
