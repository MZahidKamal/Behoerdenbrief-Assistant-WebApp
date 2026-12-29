/**
 * Unit tests for the Sentry browser settings (SECURITY §15): the
 * "empty DSN means off" rule and the scrubbing of events and breadcrumbs.
 * Every value here is invented.
 */
import type { Breadcrumb, ErrorEvent } from "@sentry/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  buildSentryBrowserOptions,
  getSentryDataSourceName,
  removeQueryAndFragmentFromUrl,
  removeSessionIntegration,
  scrubSentryBreadcrumb,
  scrubSentryEvent,
} from "@/lib/sentry/sentry-options";

const testDataSourceName = "https://public-key@o0.ingest.de.sentry.io/1";
const testAccountId = "6b0d2f9e-1c55-4a8e-9a43-0e2b7a1d5c10";

describe("getSentryDataSourceName", () => {
  it.each([
    ["missing", undefined],
    ["empty", ""],
    ["only spaces", "   "],
  ])("test_data_source_name_is_undefined_when_value_is_%s", (_label, value) => {
    // Act
    const dataSourceName = getSentryDataSourceName(value);

    // Assert
    expect(dataSourceName).toBeUndefined();
  });

  it("test_data_source_name_is_trimmed_value_when_value_is_set", () => {
    // Act
    const dataSourceName = getSentryDataSourceName(` ${testDataSourceName} `);

    // Assert
    expect(dataSourceName).toBe(testDataSourceName);
  });
});

describe("removeQueryAndFragmentFromUrl", () => {
  it.each([
    ["https://app.example/login?next=/profile", "https://app.example/login"],
    ["https://app.example/reset#access_token=secret", "https://app.example/reset"],
    ["/api/v1/me#part?query=1", "/api/v1/me"],
    ["/api/v1/me", "/api/v1/me"],
  ])("test_url_loses_query_and_fragment_for_%s", (url, expectedUrl) => {
    // Act
    const scrubbedUrl = removeQueryAndFragmentFromUrl(url);

    // Assert
    expect(scrubbedUrl).toBe(expectedUrl);
  });
});

describe("scrubSentryEvent", () => {
  it("test_event_request_keeps_only_method_and_url_without_query", () => {
    // Arrange
    const event: ErrorEvent = {
      type: undefined,
      request: {
        url: "https://app.example/profile?email=rahim@example.com#top",
        method: "GET",
        data: { first_name: "Rahim" },
        query_string: "email=rahim@example.com",
        cookies: { session: "cookie-value" },
        env: { REMOTE_ADDR: "192.0.2.1" },
        headers: { Referer: "https://app.example/login?next=/profile" },
      },
    };

    // Act
    const scrubbedEvent = scrubSentryEvent(event);

    // Assert
    expect(scrubbedEvent.request).toEqual({
      url: "https://app.example/profile",
      method: "GET",
    });
  });

  it("test_event_request_without_url_or_method_becomes_empty", () => {
    // Arrange
    const event: ErrorEvent = {
      type: undefined,
      request: { headers: { Cookie: "session=cookie-value" } },
    };

    // Act
    const scrubbedEvent = scrubSentryEvent(event);

    // Assert
    expect(scrubbedEvent.request).toEqual({});
  });

  it("test_event_user_keeps_only_id", () => {
    // Arrange
    const event: ErrorEvent = {
      type: undefined,
      user: {
        id: testAccountId,
        email: "rahim@example.com",
        username: "Rahim Uddin",
        ip_address: "192.0.2.1",
      },
    };

    // Act
    const scrubbedEvent = scrubSentryEvent(event);

    // Assert
    expect(scrubbedEvent.user).toEqual({ id: testAccountId });
  });

  it("test_event_user_without_id_is_removed", () => {
    // Arrange
    const event: ErrorEvent = {
      type: undefined,
      user: { email: "rahim@example.com" },
    };

    // Act
    const scrubbedEvent = scrubSentryEvent(event);

    // Assert
    expect(scrubbedEvent.user).toBeUndefined();
  });

  it("test_event_without_request_or_user_stays_without_them", () => {
    // Arrange
    const event: ErrorEvent = { type: undefined, message: "Invented error" };

    // Act
    const scrubbedEvent = scrubSentryEvent(event);

    // Assert
    expect(scrubbedEvent).toEqual({ type: undefined, message: "Invented error" });
  });
});

describe("scrubSentryBreadcrumb", () => {
  it("test_console_breadcrumb_is_dropped", () => {
    // Arrange
    const breadcrumb: Breadcrumb = {
      category: "console",
      message: "rahim@example.com",
    };

    // Act
    const scrubbedBreadcrumb = scrubSentryBreadcrumb(breadcrumb);

    // Assert
    expect(scrubbedBreadcrumb).toBeNull();
  });

  it("test_fetch_breadcrumb_url_loses_the_download_token", () => {
    // Arrange
    const breadcrumb: Breadcrumb = {
      category: "fetch",
      data: {
        url: "https://api.example/api/v1/downloads/invented-Token_123?a=b",
        method: "GET",
      },
    };

    // Act
    const scrubbedBreadcrumb = scrubSentryBreadcrumb(breadcrumb);

    // Assert
    expect(scrubbedBreadcrumb?.data).toEqual({
      url: "https://api.example/api/v1/downloads/***",
      method: "GET",
    });
  });

  it("test_fetch_breadcrumb_url_loses_query_and_fragment", () => {
    // Arrange
    const breadcrumb: Breadcrumb = {
      category: "fetch",
      data: {
        url: "https://api.example/api/v1/letters?search=Jobcenter",
        method: "GET",
        status_code: 200,
      },
    };

    // Act
    const scrubbedBreadcrumb = scrubSentryBreadcrumb(breadcrumb);

    // Assert
    expect(scrubbedBreadcrumb).toEqual({
      category: "fetch",
      data: {
        url: "https://api.example/api/v1/letters",
        method: "GET",
        status_code: 200,
      },
    });
  });

  it("test_navigation_breadcrumb_from_and_to_lose_query_and_fragment", () => {
    // Arrange
    const breadcrumb: Breadcrumb = {
      category: "navigation",
      data: {
        from: "/login?next=/profile",
        to: "/reset-password#access_token=secret",
      },
    };

    // Act
    const scrubbedBreadcrumb = scrubSentryBreadcrumb(breadcrumb);

    // Assert
    expect(scrubbedBreadcrumb).toEqual({
      category: "navigation",
      data: { from: "/login", to: "/reset-password" },
    });
  });

  it("test_breadcrumb_without_data_is_kept_unchanged", () => {
    // Arrange
    const breadcrumb: Breadcrumb = { category: "ui.click", message: "button" };

    // Act
    const scrubbedBreadcrumb = scrubSentryBreadcrumb(breadcrumb);

    // Assert
    expect(scrubbedBreadcrumb).toBe(breadcrumb);
  });

  it("test_breadcrumb_url_that_is_not_text_is_kept", () => {
    // Arrange
    const breadcrumb: Breadcrumb = { category: "xhr", data: { url: 42 } };

    // Act
    const scrubbedBreadcrumb = scrubSentryBreadcrumb(breadcrumb);

    // Assert
    expect(scrubbedBreadcrumb).toEqual({ category: "xhr", data: { url: 42 } });
  });
});

describe("buildSentryBrowserOptions", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("test_browser_options_turn_off_personal_data_and_tracing", () => {
    // Arrange
    vi.stubEnv("NODE_ENV", "development");

    // Act
    const browserOptions = buildSentryBrowserOptions(testDataSourceName);

    // Assert
    expect(browserOptions).toEqual({
      dsn: testDataSourceName,
      environment: "development",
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
    });
  });
});

describe("removeSessionIntegration", () => {
  it("test_session_integration_is_removed_and_others_are_kept", () => {
    // Arrange
    const defaultIntegrations = [
      { name: "GlobalHandlers" },
      { name: "BrowserSession" },
      { name: "Breadcrumbs" },
    ];

    // Act
    const integrations = removeSessionIntegration(defaultIntegrations);

    // Assert
    expect(integrations.map((integration) => integration.name)).toEqual([
      "GlobalHandlers",
      "Breadcrumbs",
    ]);
  });
});
