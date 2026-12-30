import type { TestInfo } from "@playwright/test";

/** An invented person that exists only for one test. */
export interface TestUser {
  email: string;
  firstName: string;
  lastName: string;
  dateOfBirth: string;
  password: string;
}

const usersPerWorker = 20;
let createdUserCount = 0;

/**
 * Invent a new person. The address has the reserved form
 * `e2e-<run id>-<number>@full-stack-tests.example.com`; the clean-up deletes
 * only this form. The name is new too, because the app refuses the same
 * person twice.
 *
 * @param testInfo - The running test; its worker makes the number unique.
 * @returns The person. Nothing is saved yet.
 */
export function createTestUser(testInfo: TestInfo): TestUser {
  const runId = process.env.FULL_STACK_RUN_ID;
  if (runId === undefined) {
    throw new Error("FULL_STACK_RUN_ID is missing: global-setup.ts sets it.");
  }
  createdUserCount += 1;
  const userNumber = testInfo.workerIndex * usersPerWorker + createdUserCount;
  // A name has no digits, so each digit of the id becomes a letter.
  const nameLetters = `${runId}${userNumber}`.replace(/\d/g, (digit) =>
    String.fromCharCode("g".charCodeAt(0) + Number(digit)),
  );
  return {
    email: `e2e-${runId}-${userNumber}@full-stack-tests.example.com`,
    firstName: "Erfunden",
    lastName: `Test${nameLetters}`,
    dateOfBirth: "14.05.1990",
    password: `invented-${runId}-passphrase`,
  };
}
