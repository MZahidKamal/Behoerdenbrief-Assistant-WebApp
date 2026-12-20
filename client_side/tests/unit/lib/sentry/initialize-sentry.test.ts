/**
 * Unit tests for starting Sentry in the browser (SECURITY §15): without a
 * DSN `Sentry.init` is never called; with one it gets the scrubbing
 * options. `init` is mocked, so no network call is made.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import { initializeSentry } from "@/lib/sentry/initialize-sentry";
import {
  removeSessionIntegration,
  scrubSentryBreadcrumb,
  scrubSentryEvent,
} from "@/lib/sentry/sentry-options";

// The mock is created before vi.mock runs, so the factory can use it.
const { initMock } = vi.hoisted(() => ({ initMock: vi.fn() }));

vi.mock("@sentry/react", () => ({ init: initMock }));

const testDataSourceName = "https://public-key@o0.ingest.de.sentry.io/1";

beforeEach(() => {
  initMock.mockReset();
});

describe("initializeSentry", () => {
  it.each([
    ["missing", undefined],
    ["empty", ""],
    ["only spaces", "   "],
  ])("test_sentry_is_not_started_when_dsn_is_%s", (_label, value) => {
    // Act
    initializeSentry(value);

    // Assert
    expect(initMock).not.toHaveBeenCalled();
  });

  it("test_sentry_starts_with_scrubbing_options_when_dsn_is_set", () => {
    // Act
    initializeSentry(testDataSourceName);

    // Assert
    expect(initMock).toHaveBeenCalledTimes(1);
    expect(initMock).toHaveBeenCalledWith({
      dsn: testDataSourceName,
      environment: "test",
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
