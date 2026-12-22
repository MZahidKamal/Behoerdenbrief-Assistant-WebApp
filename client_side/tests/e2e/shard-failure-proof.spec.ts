import { expect, test } from "@playwright/test";

// Fails on purpose: proves that one failed shard blocks the pull request
// (MEMORY D-325). The next commit removes this file.
test("fails on purpose to prove the required check", () => {
  expect("failing shard").toBe("green shard");
});
