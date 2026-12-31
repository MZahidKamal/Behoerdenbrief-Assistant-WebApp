import { runStackScript } from "@/tests/full-stack/support/stack-script";

/**
 * Delete the users of all full-stack runs, with their rows, logins and
 * emails.
 *
 * @throws When the test stack does not run or the clean-up fails.
 */
export function deleteAllTestUsers(): void {
  const result = runStackScript("delete");
  console.log(`Clean-up of the test users: ${result.replace(/\s+/g, " ")}`);
}
