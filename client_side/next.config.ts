import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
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
