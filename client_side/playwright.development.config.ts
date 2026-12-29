import { defineConfig, devices } from "@playwright/test";

/**
 * Playwright checks against the development server (TASKS T-437). React's
 * Strict Mode remount and its development warnings happen only in
 * `next dev`, so these checks cannot run on the production build of
 * playwright.config.ts. They run by hand, not in CI:
 * npm --prefix client_side run test:e2e '--' --config
 * playwright.development.config.ts
 */

// Port of the development server for these checks.
const developmentServerPort = 3101;
const developmentBaseUrl = `http://127.0.0.1:${developmentServerPort}`;

// The same invented public values as playwright.config.ts: both URLs
// point to closed local ports, and tests/e2e/support/end-to-end-test.ts
// fails a test that sends a request there.
const developmentServerEnvironment = {
  NEXT_PUBLIC_SUPABASE_URL: "http://127.0.0.1:54399",
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_invented_e2e_key",
  NEXT_PUBLIC_API_BASE_URL: "http://127.0.0.1:54398",
  // `next dev` does not start without it (next.config.ts).
  NEXT_PUBLIC_POLL_INTERVAL_MS: "1000",
  NEXT_TELEMETRY_DISABLED: "1",
};

export default defineConfig({
  testDir: "tests/e2e-development",
  // One development server compiles each page on first use; tests in a row
  // keep the timing stable.
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: developmentBaseUrl,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command:
      "npm run dev -- --hostname 127.0.0.1 " + `--port ${developmentServerPort}`,
    url: `${developmentBaseUrl}/login`,
    reuseExistingServer: false,
    timeout: 300_000,
    env: developmentServerEnvironment,
  },
});
