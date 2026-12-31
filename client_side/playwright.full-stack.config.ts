import { defineConfig, devices } from "@playwright/test";

/**
 * Full-stack tests (ARCHITECTURE §9.3, TASKS T-358): a production build of
 * the web app talks to the real API, worker, Supabase and Mailpit. Nothing is
 * mocked. The stack of docker-compose.full-stack-tests.yml must run first; the
 * README says how. The mocked E2E tests in tests/e2e keep their own config.
 */

const webAppPort = 3100;
const webAppBaseUrl = `http://127.0.0.1:${webAppPort}`;

// Values set here win over .env.local. Only the publishable key of the local
// Supabase is missing: `next build` reads it from .env.local, or in CI from
// the environment. Sentry is off. The push key is the invented public one of
// docker-compose.full-stack-tests.yml.
const webAppBuildEnvironment = {
  NEXT_PUBLIC_SUPABASE_URL: "http://127.0.0.1:54321",
  NEXT_PUBLIC_API_BASE_URL: "http://127.0.0.1:8100",
  NEXT_PUBLIC_POLL_INTERVAL_MS: "1000",
  NEXT_PUBLIC_SENTRY_DSN: "",
  NEXT_PUBLIC_VAPID_PUBLIC_KEY:
    "BF5M85XkB_pl9P3bpBv43Zqn5rQfu9Zo6NS9QGrsR5JeSTpJPucKCeLBjoEKLsIjvF7joicu9NZ5vOkLjajTztU",
  NEXT_TELEMETRY_DISABLED: "1",
};

export default defineConfig({
  testDir: "tests/full-stack",
  outputDir: "test-results/full-stack",
  globalSetup: "./tests/full-stack/support/global-setup.ts",
  globalTeardown: "./tests/full-stack/support/global-teardown.ts",
  forbidOnly: Boolean(process.env.CI),
  // No retries: a flaky test must fail, not pass on the second try.
  retries: 0,
  // One after the other: the tests share one real stack.
  workers: 1,
  reporter: [
    ["list"],
    [
      "./tests/support/allure-reporter.ts",
      { resultsDir: "allure-results/full-stack" },
    ],
  ],
  use: {
    baseURL: webAppBaseUrl,
    // The page never shows a token, so a screenshot can hold none.
    screenshot: "only-on-failure",
    // A trace holds every request with its session token. CI makes none, so
    // none can be uploaded by mistake.
    trace: process.env.CI ? "off" : "retain-on-failure",
  },
  projects: [
    { name: "phone", width: 375, height: 812 },
    { name: "tablet", width: 768, height: 1024 },
    { name: "desktop", width: 1440, height: 900 },
  ].map(({ name, width, height }) => ({
    name,
    use: { ...devices["Desktop Chrome"], viewport: { width, height } },
  })),
  webServer: {
    command:
      "npm run build && npm run start -- --hostname 127.0.0.1 " +
      `--port ${webAppPort}`,
    url: `${webAppBaseUrl}/login`,
    reuseExistingServer: false,
    timeout: 300_000,
    env: webAppBuildEnvironment,
  },
});
