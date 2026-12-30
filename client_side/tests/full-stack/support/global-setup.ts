import { randomBytes } from "node:crypto";

import { deleteAllTestUsers } from "@/tests/full-stack/support/clean-up";
import { expectCurrentBackendCode } from "@/tests/full-stack/support/current-code";

/**
 * Check that the stack runs the current code, remove what an interrupted run
 * has left, and choose the run id. The test processes start later and inherit
 * the environment variable.
 */
export default function globalSetup(): void {
  expectCurrentBackendCode();
  deleteAllTestUsers();
  process.env.FULL_STACK_RUN_ID = randomBytes(6).toString("hex");
}
