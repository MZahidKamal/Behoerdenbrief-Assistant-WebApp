/**
 * Unit tests for useSecretMutation (MEMORY K-137): the request gets the
 * secret, and the mutation holds only a reader that is empty after it.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useSecretMutation } from "@/lib/useSecretMutation";

const inventedSecret = "an-invented-secret-value";

let queryClient: QueryClient;

function Providers({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

/** Render the hook with a fake request. */
function renderSecretMutation(
  sendSecrets: (secret: string) => Promise<string>,
  onSuccess?: () => void,
) {
  return renderHook(() => useSecretMutation(sendSecrets, { onSuccess }), {
    wrapper: Providers,
  }).result;
}

beforeEach(() => {
  queryClient = new QueryClient({
    // Also with this default a secret is never sent again by itself.
    defaultOptions: { mutations: { retry: 2, retryDelay: 1 } },
  });
});

describe("useSecretMutation", () => {
  it("test_reader_is_empty_while_the_request_runs", async () => {
    const sendSecrets = vi.fn(() => new Promise<string>(() => {}));
    const result = renderSecretMutation(sendSecrets);

    act(() => result.current.mutate(inventedSecret));
    await waitFor(() => {
      expect(sendSecrets).toHaveBeenCalledExactlyOnceWith(inventedSecret);
    });

    const [mutation] = queryClient.getMutationCache().getAll();
    const readSecrets = mutation?.state.variables as () => unknown;
    expect(readSecrets).toBeTypeOf("function");
    expect(() => readSecrets()).toThrow("was already sent");
  });

  it("test_failed_request_is_sent_once_and_again_only_by_the_user", async () => {
    const sendSecrets = vi
      .fn<(secret: string) => Promise<string>>()
      .mockRejectedValueOnce(new Error("invented failure"))
      .mockResolvedValueOnce("invented answer");
    const result = renderSecretMutation(sendSecrets);

    act(() => result.current.mutate("first-try"));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error?.message).toBe("invented failure");
    expect(sendSecrets).toHaveBeenCalledTimes(1);
    act(() => result.current.mutate("second-try"));
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(sendSecrets.mock.calls).toEqual([["first-try"], ["second-try"]]);
    expect(result.current.data).toBe("invented answer");
  });

  it("test_both_success_functions_run_and_mutate_stays_the_same", async () => {
    const onSuccess = vi.fn();
    const onCallSuccess = vi.fn();
    const result = renderSecretMutation(async () => "answer", onSuccess);
    const firstMutate = result.current.mutate;

    act(() => firstMutate(inventedSecret, { onSuccess: onCallSuccess }));
    await waitFor(() => expect(onCallSuccess).toHaveBeenCalledTimes(1));

    expect(onSuccess).toHaveBeenCalledTimes(1);
    expect(onCallSuccess.mock.calls[0]?.[0]).toBe("answer");
    // An effect that uses it must not run again after each render.
    expect(result.current.mutate).toBe(firstMutate);
  });
});
