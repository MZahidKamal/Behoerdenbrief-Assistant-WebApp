import { deleteAllTestUsers } from "@/tests/full-stack/support/clean-up";

/** Remove the test users. Playwright also calls this after a failed test. */
export default function globalTeardown(): void {
  deleteAllTestUsers();
}
