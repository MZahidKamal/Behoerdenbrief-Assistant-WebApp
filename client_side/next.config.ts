import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";
import { getDevelopmentFileWatchPollIntervalInMilliseconds } from "./lib/development-file-watch";
import { checkRequiredPublicSettings } from "./lib/public-settings";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  experimental: {
    // No upgrade reminders: `next dev` would write a block into AGENTS.md on
    // every start (MEMORY K-82). `npm audit` and Dependabot report updates.
    agentUpgrade: false,
  },
  // Polling only when docker-compose.yml sets the variable (ARCHITECTURE §12.3).
  watchOptions: {
    pollIntervalMs: getDevelopmentFileWatchPollIntervalInMilliseconds(
      process.env.DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS,
    ),
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

// The next-intl plugin connects our language setup in i18n/request.ts
// to Next.js, so every page can read the language and the texts.
const withNextIntl = createNextIntlPlugin();

/**
 * Give the settings of Next.js. `next dev` first checks the required
 * `NEXT_PUBLIC_*` values, so a missing one stops the start and not a page
 * later. The build in the CI has none on purpose (MEMORY D-151, D-372).
 *
 * @param phase - What Next.js does, for example the development server.
 * @returns The settings.
 */
export default function getNextConfig(phase: string): NextConfig {
  if (phase === PHASE_DEVELOPMENT_SERVER) {
    checkRequiredPublicSettings(process.env);
  }
  return withNextIntl(nextConfig);
}
