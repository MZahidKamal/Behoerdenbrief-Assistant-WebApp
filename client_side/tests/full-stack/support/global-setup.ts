import { randomBytes } from "node:crypto";

import { deleteAllTestUsers } from "@/tests/full-stack/support/clean-up";
import { expectCurrentBackendCode } from "@/tests/full-stack/support/current-code";
import { readTrialDays } from "@/tests/full-stack/support/stack-script";

/**
 * Check that the stack runs the current code and has a trial plan, remove what
 * an interrupted run has left, and choose the run id. The test processes start
 * later and inherit the environment variable.
 */
export default function globalSetup(): void {
  expectCurrentBackendCode();
  // The tests never add a plan: the database can be the one of the developer.
  if (readTrialDays() === null) {
    throw new Error(
      "The database has no active trial plan. Add the start data first: " +
        "docker compose exec server python -m app.command_line " +
        "seed_initial_data (README, Full-stack tests, step 1).",
    );
  }
  deleteAllTestUsers();
  process.env.FULL_STACK_RUN_ID = randomBytes(6).toString("hex");
}
