/**
 * Unit tests for the Sentry user (SECURITY §15): only the account id is
 * attached, and the user is removed again. `setUser` is mocked.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import { clearSentryUser, setSentryUserId } from "@/lib/sentry/sentry-user";

// The mock is created before vi.mock runs, so the factory can use it.
const { setUserMock } = vi.hoisted(() => ({ setUserMock: vi.fn() }));

vi.mock("@sentry/react", () => ({ setUser: setUserMock }));

const testAccountId = "6b0d2f9e-1c55-4a8e-9a43-0e2b7a1d5c10";

beforeEach(() => {
  setUserMock.mockReset();
});

describe("Sentry user", () => {
  it("test_set_sentry_user_id_attaches_only_the_account_id", () => {
    // Act
    setSentryUserId(testAccountId);

    // Assert
    expect(setUserMock).toHaveBeenCalledTimes(1);
    expect(setUserMock).toHaveBeenCalledWith({ id: testAccountId });
  });

  it("test_clear_sentry_user_removes_the_user", () => {
    // Act
    clearSentryUser();

    // Assert
    expect(setUserMock).toHaveBeenCalledTimes(1);
    expect(setUserMock).toHaveBeenCalledWith(null);
  });
});
