/**
 * Unit test for useChangeOwnPassword (SCREENS S-13; MEMORY D-211): the whole
 * password change counts as a step that lifts the session, also before the
 * 2FA code is checked. The Supabase auth client is a fake.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { useChangeOwnPassword } from "@/features/profile/hooks/useChangeOwnPassword";
import { waitForSessionUpgrades } from "@/lib/session-upgrade";

// The mock is created before vi.mock runs, so the factory can use it.
const { signInWithPasswordMock } = vi.hoisted(() => ({
  signInWithPasswordMock: vi.fn(),
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({ signInWithPassword: signInWithPasswordMock }),
}));

/** Let every waiting promise finish. */
async function finishWaitingPromises() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("useChangeOwnPassword", () => {
  it("test_password_change_is_a_session_upgrade_until_it_ends", async () => {
    // Arrange: the new login has not answered yet.
    let answerLogin: (answer: unknown) => void = () => undefined;
    signInWithPasswordMock.mockReturnValue(
      new Promise((resolve) => {
        answerLogin = resolve;
      }),
    );
    const queryClient = new QueryClient();
    const { result } = renderHook(() => useChangeOwnPassword(), {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      ),
    });
    const onUpgradesEnded = vi.fn();

    // Act
    act(() => {
      result.current.mutate({
        email: "amina.rahman@example.test",
        currentPassword: "invented-current-passphrase",
        newPassword: "invented-new-passphrase",
        secondFactorCode: "123456",
      });
    });
    await finishWaitingPromises();
    void waitForSessionUpgrades().then(onUpgradesEnded);
    await finishWaitingPromises();

    // Assert: still running, then over, also when the change fails.
    expect(signInWithPasswordMock).toHaveBeenCalledTimes(1);
    expect(onUpgradesEnded).not.toHaveBeenCalled();
    answerLogin({ data: { session: null }, error: { status: 400 } });
    await waitFor(() => expect(onUpgradesEnded).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(result.current.isError).toBe(true));
  });
});
