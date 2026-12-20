/**
 * Start Sentry in the browser, but only when a DSN is set (SECURITY §15).
 * Without a DSN, `Sentry.init` is never called, so Sentry sends nothing.
 */
import { init } from "@sentry/react";

import {
  buildSentryBrowserOptions,
  getSentryDataSourceName,
} from "@/lib/sentry/sentry-options";

/**
 * Start Sentry with the scrubbing options, or do nothing without a DSN.
 *
 * @param configuredDataSourceName - The value of `NEXT_PUBLIC_SENTRY_DSN`.
 */
export function initializeSentry(
  configuredDataSourceName: string | undefined,
): void {
  const dataSourceName = getSentryDataSourceName(configuredDataSourceName);
  if (dataSourceName === undefined) {
    return;
  }
  init(buildSentryBrowserOptions(dataSourceName));
}
