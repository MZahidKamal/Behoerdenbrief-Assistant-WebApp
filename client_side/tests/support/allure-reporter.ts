import { rmSync } from "node:fs";
import path from "node:path";

import type {
  Suite,
  TestCase,
  TestError,
  TestResult,
  TestStep,
} from "@playwright/test/reporter";
import { AllureReporter } from "allure-playwright";

import { labelsBySpecFile } from "./allure-labels";

const testsFolder = path.resolve(__dirname, "..");

function getSpecFile(test: TestCase): string {
  return path
    .relative(testsFolder, test.location.file)
    .split(path.sep)
    .join("/");
}

/**
 * Keep only the first line of an error, without the query of an address, and
 * the place in the test. The other lines can hold typed values, the call log
 * and paths of this computer; they are in the output of the run.
 *
 * @param error - The error of Playwright.
 * @returns The short error, without a stack.
 */
export function shortenError(error: TestError): TestError {
  const firstLine = (error.message ?? "Unknown error").split("\n", 1)[0];
  const place =
    error.location === undefined
      ? ""
      : ` (${path.basename(error.location.file)}:${error.location.line})`;
  return { message: firstLine.replace(/[?#]\S*/g, "?…") + place };
}

/**
 * The Allure reporter of the Playwright tests (RULES §10.3, MEMORY D-167).
 * The repository is public, so its artifacts are too. The results hold only:
 * the test name, the labels of allure-labels.ts, the `test.step` steps, the
 * short error and the screenshots of a failed test. Never a trace, a page
 * snapshot, console output, a step of the browser API or the name of this
 * computer. tests/support/check-allure-results.mts checks this again.
 */
export default class SafeAllureReporter extends AllureReporter {
  private readonly stepViews = new WeakMap<TestStep, TestStep>();

  constructor(options: { resultsDir: string }) {
    // `detail: false` leaves out every step that is not a `test.step`.
    super({ ...options, detail: false });
    process.env.ALLURE_HOST_NAME = "test-computer";
  }

  onBegin(suite: Suite): void {
    // Results of an older run would be counted as results of this one.
    if (this.options.resultsDir !== undefined) {
      rmSync(this.options.resultsDir, { recursive: true, force: true });
    }
    super.onBegin(suite);
  }

  onTestBegin(test: TestCase, result: TestResult): void {
    const labels = labelsBySpecFile[getSpecFile(test)];
    const annotations = [
      { type: "allure.label.feature", description: labels?.feature },
      ...(labels?.stories ?? []).map((story) => ({
        type: "allure.label.story",
        description: story,
      })),
    ].filter(({ description }) => description !== undefined);
    // A view of the test, so the other reporters do not see the labels.
    super.onTestBegin(
      Object.create(test, { annotations: { value: annotations } }) as TestCase,
      result,
    );
  }

  onStepBegin(test: TestCase, result: TestResult, step: TestStep): void {
    if (step.category !== "test.step") return;
    super.onStepBegin(test, result, this.getStepView(step));
  }

  onStepEnd(test: TestCase, result: TestResult, step: TestStep): void {
    if (step.category !== "test.step") return;
    super.onStepEnd(test, result, this.getStepView(step));
  }

  /**
   * Give the step with its short error. Allure finds a step again by its
   * object, so the start, the end and the parent need the same view.
   */
  private getStepView(step: TestStep): TestStep {
    const knownView = this.stepViews.get(step);
    if (knownView !== undefined) return knownView;
    const view = Object.create(step, {
      error: { get: () => step.error && shortenError(step.error) },
      parent: { get: () => step.parent && this.getStepView(step.parent) },
    }) as TestStep;
    this.stepViews.set(step, view);
    return view;
  }

  async onTestEnd(test: TestCase, result: TestResult): Promise<void> {
    await super.onTestEnd(test, {
      ...result,
      errors: result.errors.map(shortenError),
      attachments: result.attachments.filter(
        ({ name, contentType }) =>
          name === "screenshot" && contentType === "image/png",
      ),
      stdout: [],
      stderr: [],
    });
  }
}
