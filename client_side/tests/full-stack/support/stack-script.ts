import { execFileSync } from "node:child_process";

// Compose builds this name from the project and the service of
// docker-compose.full-stack-tests.yml.
const serverContainerName = "bbaw_full_stack_tests-server-1";

/**
 * Run server_side/scripts/full_stack_clean_up.py inside the server container,
 * so no secret key reaches Node.js. It refuses every target that is not the
 * local test stack.
 *
 * @param scriptArguments - The command and its address.
 * @returns The JSON output of the script.
 * @throws When the test stack does not run or the script refuses.
 */
export function runStackScript(...scriptArguments: string[]): string {
  return execFileSync(
    "docker",
    [
      "exec",
      "--env",
      "PYTHONPATH=/app",
      serverContainerName,
      "python",
      "/full_stack_tests/full_stack_clean_up.py",
      ...scriptArguments,
    ],
    { encoding: "utf8" },
  );
}

/**
 * Read how many days the free trial of a new user has.
 *
 * @returns The days of the active trial plan, or null without such a plan.
 */
export function readTrialDays(): number | null {
  const { trial_days: trialDays } = JSON.parse(runStackScript("trial-days")) as {
    trial_days: number | null;
  };
  return trialDays;
}

/**
 * Count what a registration has left in the database.
 *
 * @param emailAddress - The reserved address of a test user.
 * @returns The number of users and of logins with this address.
 */
export function countAccounts(emailAddress: string): {
  users: number;
  logins: number;
} {
  return JSON.parse(runStackScript("accounts", emailAddress)) as {
    users: number;
    logins: number;
  };
}

/**
 * Count the push devices that the database holds for one account.
 *
 * @param emailAddress - The reserved address of a test user.
 * @returns The number of devices.
 */
export function countPushDevices(emailAddress: string): number {
  const { push_devices: pushDeviceCount } = JSON.parse(
    runStackScript("push-devices", emailAddress),
  ) as { push_devices: number };
  return pushDeviceCount;
}
