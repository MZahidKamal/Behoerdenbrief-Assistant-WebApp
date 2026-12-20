/**
 * Unit tests for `instrumentation-client.ts`, which Next.js runs in the
 * browser before the app becomes interactive. Each test loads the file
 * fresh with its own `NEXT_PUBLIC_SENTRY_DSN`; `Sentry.init` is mocked, so
 * no network call is made.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// The mock is created before vi.mock runs, so the factory can use it.
const { initMock } = vi.hoisted(() => ({ initMock: vi.fn() }));

vi.mock("@sentry/react", () => ({ init: initMock }));

const testDataSourceName = "https://public-key@o0.ingest.de.sentry.io/1";

beforeEach(() => {
  initMock.mockReset();
  vi.resetModules();
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("instrumentation-client", () => {
  it("test_instrumentation_does_not_start_sentry_when_dsn_is_empty", async () => {
    // Arrange
    vi.stubEnv("NEXT_PUBLIC_SENTRY_DSN", "");

    // Act
    await import("@/instrumentation-client");

    // Assert
    expect(initMock).not.toHaveBeenCalled();
  });

  it("test_instrumentation_starts_sentry_with_dsn_when_dsn_is_set", async () => {
    // Arrange
    vi.stubEnv("NEXT_PUBLIC_SENTRY_DSN", testDataSourceName);

    // Act
    await import("@/instrumentation-client");

    // Assert
    expect(initMock).toHaveBeenCalledTimes(1);
    expect(initMock).toHaveBeenCalledWith(
      expect.objectContaining({ dsn: testDataSourceName }),
    );
  });
});
