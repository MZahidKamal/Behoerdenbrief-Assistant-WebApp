import { execFileSync } from "node:child_process";

// Compose builds this name from the project and the service of
// docker-compose.full-stack-tests.yml.
const serverContainerName = "bbaw_full_stack_tests-server-1";

/**
 * Delete the users of all full-stack runs, with their rows, logins and
 * emails. The script runs inside the server container, so no secret key
 * reaches Node.js. It refuses every target that is not the local test stack
 * (server_side/scripts/full_stack_clean_up.py).
 *
 * @throws When the test stack does not run or the clean-up fails.
 */
export function deleteAllTestUsers(): void {
  const result = execFileSync(
    "docker",
    [
      "exec",
      "--env",
      "PYTHONPATH=/app",
      serverContainerName,
      "python",
      "/full_stack_tests/full_stack_clean_up.py",
      "delete",
    ],
    { encoding: "utf8" },
  );
  console.log(`Clean-up of the test users: ${result.replace(/\s+/g, " ")}`);
}
