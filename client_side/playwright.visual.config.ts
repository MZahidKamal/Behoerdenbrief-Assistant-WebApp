import { defineConfig } from "@playwright/test";

import endToEndConfig from "./playwright.config";

/**
 * Visual regression tests (TASKS T-450): screenshots of the built pages
 * compared with the baselines in tests/visual/__screenshots__/.
 *
 * The tests and the app run on the host; only the browser runs in the
 * official Playwright image, so the pixels are the same on every machine
 * and in CI. Start it first, with host networking (Docker Desktop:
 * "Enable host networking"), bound to 127.0.0.1 only:
 *
 *   docker run --rm --init --network host
 *     mcr.microsoft.com/playwright:v1.66.0@sha256:b12142793c89073ba625e38174cb5b5b3229b67ab03748cba8e304acf352029b
 *     /bin/sh -c "npx -y playwright@1.66.0 run-server --port 3200 --host 127.0.0.1"
 *
 * The image version must match @playwright/test in package.json.
 */

// The browser server in the container (host networking).
const browserServerEndpoint = "ws://127.0.0.1:3200/";

export default defineConfig({
  testDir: "tests/visual",
  fullyParallel: true,
  // A forgotten test.only fails the CI run.
  forbidOnly: Boolean(process.env.CI),
  // No retries: an unstable screenshot must fail, not pass on a retry.
  retries: 0,
  reporter: process.env.CI
    ? [["list"], ["html", { open: "never" }]]
    : [["list"]],
  // One baseline per name for every machine: no OS or project in the path.
  snapshotPathTemplate: "{testDir}/__screenshots__/{testFileName}/{arg}{ext}",
  use: {
    // The same server as the E2E tests (playwright.config.ts).
    baseURL: "http://127.0.0.1:3100",
    connectOptions: { wsEndpoint: browserServerEndpoint },
    // No motion in a screenshot (DESIGN_HANDOFF §5).
    reducedMotion: "reduce",
    colorScheme: "light",
    locale: "en-US",
    timezoneId: "Europe/Berlin",
    trace: "retain-on-failure",
  },
  expect: {
    toHaveScreenshot: {
      animations: "disabled",
      caret: "hide",
      scale: "css",
      // Exact colours: the default 0.2 hides a small token colour change.
      // Up to 25 changed pixels pass: from load to load only the header UK
      // flag and theme icon differ, by 5 to 17 pixels, mostly at 375 px.
      // Real changes move far more pixels (MEMORY D-309).
      threshold: 0,
      maxDiffPixels: 25,
    },
  },
  webServer: endToEndConfig.webServer,
});
