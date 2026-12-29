/**
 * Sentry settings for the browser (SECURITY §15). Sentry gets errors with
 * the account id only: no request body, headers, cookies, query strings,
 * console messages or other user fields. An empty
 * `NEXT_PUBLIC_SENTRY_DSN` keeps Sentry off.
 */
import type {
  Breadcrumb,
  BrowserOptions,
  ErrorEvent,
  getDefaultIntegrations,
} from "@sentry/react";

// One Sentry integration; @sentry/react does not export its type by name.
type Integration = ReturnType<typeof getDefaultIntegrations>[number];

// The breadcrumb data fields that hold a URL: fetch and XHR use `url`,
// a navigation uses `from` and `to`.
const breadcrumbUrlDataKeys = ["url", "from", "to"] as const;

/**
 * Give the Sentry DSN, or nothing when Sentry must stay off.
 *
 * @param configuredDataSourceName - The value of `NEXT_PUBLIC_SENTRY_DSN`.
 * @returns The trimmed DSN, or undefined when it is missing or empty.
 */
export function getSentryDataSourceName(
  configuredDataSourceName: string | undefined,
): string | undefined {
  const trimmedDataSourceName = configuredDataSourceName?.trim();
  return trimmedDataSourceName ? trimmedDataSourceName : undefined;
}

/**
 * Remove the query string and the fragment of a URL. Both can hold
 * personal data or tokens, such as a login link's fragment.
 *
 * @param url - A full or relative URL.
 * @returns The URL up to the first `?` or `#`.
 */
export function removeQueryAndFragmentFromUrl(url: string): string {
  const queryOrFragmentStart = url.search(/[?#]/);
  return queryOrFragmentStart === -1 ? url : url.slice(0, queryOrFragmentStart);
}

// The path of a file download ends with a token that opens the file.
const downloadTokenPattern = /(\/api\/v1\/downloads\/)[^/]+/;

/**
 * Remove everything secret from the URL of a request: the query, the
 * fragment and the token of a file download. The server shows the same
 * `***` in its answers and logs (SECURITY §15).
 *
 * @param url - A full or relative URL.
 * @returns The URL without these parts.
 */
export function scrubRequestUrl(url: string): string {
  return removeQueryAndFragmentFromUrl(url).replace(
    downloadTokenPattern,
    "$1***",
  );
}

/**
 * Remove personal data from an error event before Sentry sends it. The
 * request keeps only its method and its URL without query and fragment;
 * the user keeps only the id.
 *
 * @param event - The error event Sentry is about to send.
 * @returns The same event without the removed fields.
 */
export function scrubSentryEvent(event: ErrorEvent): ErrorEvent {
  if (event.request !== undefined) {
    const { url, method } = event.request;
    event.request = {
      ...(url === undefined ? {} : { url: removeQueryAndFragmentFromUrl(url) }),
      ...(method === undefined ? {} : { method }),
    };
  }
  if (event.user !== undefined) {
    const { id } = event.user;
    event.user = id === undefined ? undefined : { id };
  }
  return event;
}

/**
 * Remove personal data from a breadcrumb before Sentry keeps it. Console
 * breadcrumbs are dropped, because a console message can hold any data;
 * URLs lose their query, their fragment and the token of a file download.
 *
 * @param breadcrumb - The breadcrumb Sentry is about to keep.
 * @returns The scrubbed breadcrumb, or null to drop it.
 */
export function scrubSentryBreadcrumb(breadcrumb: Breadcrumb): Breadcrumb | null {
  if (breadcrumb.category === "console") {
    return null;
  }
  if (breadcrumb.data === undefined) {
    return breadcrumb;
  }
  const scrubbedData = { ...breadcrumb.data };
  for (const urlDataKey of breadcrumbUrlDataKeys) {
    const urlValue: unknown = scrubbedData[urlDataKey];
    if (typeof urlValue === "string") {
      scrubbedData[urlDataKey] = scrubRequestUrl(urlValue);
    }
  }
  return { ...breadcrumb, data: scrubbedData };
}

/**
 * Remove the session integration from Sentry's default integrations, so
 * the browser sends no session ping on each page load; only errors are
 * sent (SECURITY §15).
 *
 * @param defaultIntegrations - The integrations Sentry would use.
 * @returns The same integrations without `BrowserSession`.
 */
export function removeSessionIntegration(
  defaultIntegrations: Integration[],
): Integration[] {
  return defaultIntegrations.filter(
    (integration) => integration.name !== "BrowserSession",
  );
}

/**
 * Build the options of `Sentry.init` in the browser: no collected user
 * info, cookies, headers, bodies or query strings, no tracing, no
 * session pings, and the two scrub functions. In this SDK
 * `dataCollection` takes the place of `sendDefaultPii`, and every part of
 * it collects by default.
 *
 * @param dataSourceName - The Sentry DSN; never empty.
 * @returns The browser options.
 */
export function buildSentryBrowserOptions(
  dataSourceName: string,
): BrowserOptions {
  return {
    dsn: dataSourceName,
    // Without it the SDK says "production", also on the dev server.
    environment: process.env.NODE_ENV,
    dataCollection: {
      userInfo: false,
      cookies: false,
      httpHeaders: false,
      httpBodies: [],
      urlQueryParams: false,
    },
    tracesSampleRate: 0,
    integrations: removeSessionIntegration,
    beforeSend: scrubSentryEvent,
    beforeBreadcrumb: scrubSentryBreadcrumb,
  };
}
