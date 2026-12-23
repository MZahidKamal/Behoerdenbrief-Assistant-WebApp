import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";
import { getDevelopmentFileWatchPollIntervalInMilliseconds } from "./lib/development-file-watch";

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

export default withNextIntl(nextConfig);
