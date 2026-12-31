/**
 * @vitest-environment node
 *
 * The Allure results of the Playwright tests can be read by everybody
 * (RULES §10.3): the reporter leaves out everything that can hold a typed
 * value, and the check before the upload finds what still gets in.
 */
import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { hostname, tmpdir } from "node:os";
import path from "node:path";
import type {
  Suite,
  TestCase,
  TestResult,
  TestStep,
} from "@playwright/test/reporter";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import SafeAllureReporter from "@/tests/support/allure-reporter";
import { countForbiddenContent } from "@/tests/support/check-allure-results.mjs";

const typedPassword = "invented-e2e-passphrase";
const pngPicture = Buffer.from("89504e470d0a1a0a00", "hex");
const testsFolder = path.resolve(__dirname, "../..");

let resultsFolder: string;

beforeEach(() => {
  resultsFolder = mkdtempSync(path.join(tmpdir(), "allure-results-"));
});

afterEach(() => {
  rmSync(resultsFolder, { recursive: true, force: true });
});

function buildStep(category: string, title: string): TestStep {
  return {
    category,
    title,
    startTime: new Date(0),
    duration: 1,
    steps: [],
    attachments: [],
    annotations: [],
    titlePath: () => [title],
    error: {
      message: `Error: step failed\nfill("${typedPassword}")`,
      stack: `at ${testsFolder}`,
    },
  } as unknown as TestStep;
}

/** Report one failed test in which every part holds the typed password. */
async function reportFailedTest(): Promise<void> {
  const file = path.join(testsFolder, "e2e/login-page.spec.ts");
  const project = { name: "chromium", testDir: path.dirname(file) };
  const test = {
    id: "1",
    title: "test_login_works",
    location: { file, line: 7, column: 1 },
    tags: [],
    annotations: [{ type: "note", description: typedPassword }],
    expectedStatus: "passed",
    repeatEachIndex: 0,
    titlePath: () => ["", "chromium", "login-page.spec.ts", "test_login_works"],
    parent: {
      project: () => project,
      titlePath: () => ["", "chromium", "login-page.spec.ts"],
    },
  } as unknown as TestCase;
  const result = {
    status: "failed",
    startTime: new Date(0),
    duration: 5,
    retry: 0,
    parallelIndex: 0,
    stdout: [typedPassword],
    stderr: [typedPassword],
    errors: [
      {
        message:
          `Error: page.goto: failed at http://127.0.0.1/x?token_hash=abc now\n` +
          `Received: "${typedPassword}"`,
        stack: `at ${file}:9:1`,
        location: { file, line: 9, column: 1 },
      },
    ],
    attachments: [
      { name: "screenshot", contentType: "image/png", body: pngPicture },
      { name: "trace", contentType: "application/zip", body: Buffer.from("zip") },
      {
        name: "error-context",
        contentType: "text/markdown",
        body: Buffer.from(typedPassword),
      },
    ],
  } as unknown as TestResult;

  const reporter = new SafeAllureReporter({ resultsDir: resultsFolder });
  reporter.onConfigure({
    projects: [project],
    rootDir: project.testDir,
  } as never);
  reporter.onBegin({ allTests: () => [test] } as unknown as Suite);
  reporter.onTestBegin(test, result);
  for (const step of [
    buildStep("test.step", "log in"),
    buildStep("pw:api", `Fill "${typedPassword}"`),
    buildStep("expect", `Expect "toHaveValue" ${typedPassword}`),
  ]) {
    reporter.onStepBegin(test, result, step);
    reporter.onStepEnd(test, result, step);
  }
  await reporter.onTestEnd(test, result);
  await reporter.onEnd();
}

describe("Allure results of the Playwright tests", () => {
  it("test_failed_test_keeps_labels_steps_and_only_the_picture", async () => {
    await reportFailedTest();
    const files = readdirSync(resultsFolder);
    const resultFile = files.find((name) => name.endsWith("-result.json"));
    const text = readFileSync(path.join(resultsFolder, resultFile ?? ""), "utf8");
    const report = JSON.parse(text) as {
      labels: { name: string; value: string }[];
      steps: { name: string; statusDetails: { message?: string } }[];
      statusDetails: { message: string; trace?: string };
    };

    expect(files).toHaveLength(2);
    expect(text).not.toContain(typedPassword);
    expect(
      report.labels.filter(({ name }) => ["feature", "story"].includes(name)),
    ).toEqual([
      { name: "feature", value: "users" },
      { name: "story", value: "A-01" },
    ]);
    // "log in" is closed before the picture, so the picture is not inside it.
    expect(report.steps.map(({ name }) => name)).toEqual(["log in", "screenshot"]);
    expect(report.steps[0].statusDetails.message).toBe("Error: step failed");
    expect(report.statusDetails.message).toBe(
      "Error: page.goto: failed at http://127.0.0.1/x?… now (login-page.spec.ts:9)",
    );
    const { testCount, findCounts } = countForbiddenContent(resultsFolder);
    expect(testCount).toBe(1);
    expect(Object.values(findCounts).filter((count) => count > 0)).toEqual([]);
  });

  it("test_new_run_removes_the_results_of_the_run_before", async () => {
    writeFileSync(path.join(resultsFolder, "old-result.json"), "{}");
    await reportFailedTest();
    expect(readdirSync(resultsFolder)).not.toContain("old-result.json");
  });

  it.each([
    ["session tokens", '{"message":"eyJhbGciOiJIUzI1NiJ9.e30.x"}'],
    ["links with a token", '{"message":"/reset-password?token_hash=abc"}'],
    ["keys", '{"message":"sb_secret_abc"}'],
    ["typed passwords and setup keys", `{"message":"${typedPassword}"}`],
    ["typed passwords and setup keys", '{"message":"INVENTEDE2ETOTPSECRET"}'],
    ["6-digit codes", '{"message":"Received: 482913"}'],
    ["request headers", '{"message":"authorization: x"}'],
    ["steps of the browser API", '{"name":"Fill \\"abc\\" locator(#code)"}'],
    ["paths of a computer", '{"trace":"at D:\\\\work\\\\a.spec.ts"}'],
    ["paths of a computer", '{"trace":"at /home/runner/a.spec.ts"}'],
    [
      "name of this computer or its user folder",
      JSON.stringify({ host: hostname() }),
    ],
  ])("test_check_finds_%s", (kind, content) => {
    writeFileSync(path.join(resultsFolder, "a-result.json"), content);
    expect(countForbiddenContent(resultsFolder).findCounts[kind]).toBe(1);
  });

  it("test_check_counts_no_test_when_the_folder_is_missing", () => {
    const missingFolder = path.join(resultsFolder, "missing");
    expect(countForbiddenContent(missingFolder).testCount).toBe(0);
  });

  it("test_check_finds_a_trace_and_a_text_with_the_name_of_a_picture", () => {
    writeFileSync(path.join(resultsFolder, "a-attachment.zip"), "PK");
    writeFileSync(path.join(resultsFolder, "b-attachment.png"), "text");
    expect(
      countForbiddenContent(resultsFolder).findCounts[
        "files that are no result and no PNG picture"
      ],
    ).toBe(2);
  });
});
