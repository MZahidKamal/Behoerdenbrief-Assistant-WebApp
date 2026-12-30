/**
 * Unit tests for useOwnTotpFactor (TASKS T-467): a request without an answer
 * has waited long enough already, so its error shows after one try.
 */
import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useOwnTotpFactor } from "@/features/profile/hooks/useOwnTotpFactor";
import { SecondFactorCodeError } from "@/features/users/login-errors";
import { getVerifiedTotpFactorId } from "@/features/users/totp-verification";
import { createQueryClient } from "@/lib/query-client";

vi.mock("@/features/users/totp-verification", () => ({
  getVerifiedTotpFactorId: vi.fn(),
}));

vi.mock("@/lib/supabase", () => ({ getSupabaseAuthClient: () => ({}) }));

/** Let the factors fail with this status, and wait for one minute. */
async function readFactorWithError(status: number) {
  vi.mocked(getVerifiedTotpFactorId).mockRejectedValue(
    new SecondFactorCodeError(status),
  );
  const queryClient = createQueryClient();
  const { result } = renderHook(() => useOwnTotpFactor(), {
    wrapper: ({ children }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    ),
  });
  await act(() => vi.advanceTimersByTimeAsync(0));
  const isErrorAfterOneTry = result.current.isError;
  await act(() => vi.advanceTimersByTimeAsync(60_000));
  return {
    isErrorAfterOneTry,
    isError: result.current.isError,
    tryCount: vi.mocked(getVerifiedTotpFactorId).mock.calls.length,
  };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.mocked(getVerifiedTotpFactorId).mockReset();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("useOwnTotpFactor", () => {
  it("test_error_without_an_answer_shows_after_one_try", async () => {
    expect(await readFactorWithError(0)).toEqual({
      isErrorAfterOneTry: true,
      isError: true,
      tryCount: 1,
    });
  });

  it("test_error_of_the_server_is_tried_again_first", async () => {
    const { isErrorAfterOneTry, isError, tryCount } =
      await readFactorWithError(500);
    expect(isErrorAfterOneTry).toBe(false);
    expect(isError).toBe(true);
    expect(tryCount).toBeGreaterThan(1);
  });
});
