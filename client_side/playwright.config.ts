import { defineConfig, devices } from "@playwright/test";

/**
 * Playwright E2E tests of the logged-out pages (TASKS T-427). They run in
 * Chromium against a production build (`next build`, then `next start`) on
 * port 3100, so the development server and the Docker client on port 3000
 * stay untouched. Vitest reads only `tests/unit/`, so the two never mix.
 */

// Port of the E2E server.
const endToEndServerPort = 3100;
const endToEndBaseUrl = `http://127.0.0.1:${endToEndServerPort}`;

// Invented public values for the build. Next.js writes NEXT_PUBLIC_* values
// into the browser code at build time, and every page creates the Supabase
// auth client, so the build needs them. Both URLs point to closed local
// ports: a logged-out page sends no request there, and a stray request fails
// at once instead of reaching a real service. Values set here win over any
// .env file of the developer.
const endToEndBuildEnvironment = {
  NEXT_PUBLIC_SUPABASE_URL: "http://127.0.0.1:54399",
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_invented_e2e_key",
  NEXT_PUBLIC_API_BASE_URL: "http://127.0.0.1:54398",
  NEXT_TELEMETRY_DISABLED: "1",
};

// Build with the invented public values, then start the production
// server. This runs locally and in CI alike: the Build step of ci.yml has
// no NEXT_PUBLIC_* values on purpose (MEMORY D-151), so its build cannot
// be reused here.
const endToEndServerCommand =
  "npm run build && npm run start -- --hostname 127.0.0.1 " +
  `--port ${endToEndServerPort}`;

export default defineConfig({
  testDir: "tests/e2e",
  fullyParallel: true,
  // A forgotten test.only fails the CI run.
  forbidOnly: Boolean(process.env.CI),
  // No retries: a flaky test must fail, not pass on the second try.
  retries: 0,
  // The CI runner has 4 cores. The default is half of them, and the E2E step
  // then takes most of the time limit of the job. Locally the default stays.
  workers: process.env.CI ? 4 : undefined,
  reporter: process.env.CI
    ? [["list"], ["html", { open: "never" }]]
    : [["list"]],
  use: {
    baseURL: endToEndBaseUrl,
    // Screenshots only on failure; there are no screenshot baselines.
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  // Chromium only. Phone and tablet widths are set in the tests.
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: endToEndServerCommand,
    url: `${endToEndBaseUrl}/login`,
    reuseExistingServer: false,
    // The production build takes longer than the default 60 seconds.
    timeout: 300_000,
    env: endToEndBuildEnvironment,
  },
});
