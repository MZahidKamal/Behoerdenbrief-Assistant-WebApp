/**
 * No sent secret stays in the memory of TanStack Query (MEMORY K-137). A
 * mutation keeps what it was called with and what it returns, and its
 * observer keeps the mutation as long as the page is in the document. So
 * these tests look into both, while the request runs and after its end.
 */
import {
  MutationObserver,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useChangeOwnPassword } from "@/features/profile/hooks/useChangeOwnPassword";
import {
  useConfirmTotpSetup,
  useStartTotpSetup,
  useTurnOffTotp,
} from "@/features/profile/hooks/useTotpFactorChanges";
import { useCheckRecoveryLink } from "@/features/users/hooks/useCheckRecoveryLink";
import { useCreateRegistration } from "@/features/users/hooks/useCreateRegistration";
import { useLogIn } from "@/features/users/hooks/useLogIn";
import { useSetNewPassword } from "@/features/users/hooks/useSetNewPassword";
import { useVerifyRegistration } from "@/features/users/hooks/useVerifyRegistration";
import { useVerifyResetSecondFactor } from "@/features/users/hooks/useVerifyResetSecondFactor";
import { useVerifySecondFactor } from "@/features/users/hooks/useVerifySecondFactor";
import { hasRunningChange } from "@/lib/running-changes";
import {
  buildFactorList,
  buildTotpFactor,
  testChallengeId,
  testTotpFactorId,
} from "@/tests/support/second-factor";

const inventedSecret = "an-invented-secret-value";

// The mocks are created before vi.mock runs, so the factories can use them.
const fakes = vi.hoisted(() => ({
  hasFailed: false,
  receivedValues: [] as unknown[],
}));

/** Remember what a request got, and answer like Supabase Auth. */
async function answer(received: unknown, data: unknown) {
  fakes.receivedValues.push(received);
  return fakes.hasFailed
    ? { data: null, error: { status: 500 } }
    : { data, error: null };
}

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: async (path: string, options: unknown) => {
    fakes.receivedValues.push(options);
    if (fakes.hasFailed) {
      throw new Error(`The invented server refused ${path}.`);
    }
    return {};
  },
}));

vi.mock("@/lib/browser-logout", () => ({ endBrowserSession: async () => {} }));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({ getAccessToken: async () => "invented-token" }),
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => {
    const user = { id: "user-id", factors: [] };
    const session = { access_token: "invented-token", user };
    return {
      signInWithPassword: (values: unknown) => answer(values, { user, session }),
      verifyOtp: (values: unknown) => answer(values, { user, session }),
      getSession: async () => ({ data: { session }, error: null }),
      refreshSession: async () => ({ data: { session }, error: null }),
      mfa: {
        listFactors: async () =>
          buildFactorList([buildTotpFactor(testTotpFactorId, "verified")]),
        challenge: async () => ({ data: { id: testChallengeId }, error: null }),
        verify: (values: unknown) =>
          answer(values, { access_token: "invented-token" }),
        unenroll: (values: unknown) => answer(values, {}),
        enroll: (values: unknown) =>
          answer(values, {
            id: "new-factor-id",
            totp: { qr_code: inventedSecret, secret: inventedSecret },
          }),
      },
    };
  },
}));

const testEmail = "rahim@example.com";
const codeCheck = { factorId: testTotpFactorId, code: inventedSecret };

// Every request with a secret: its hook and what the form sends.
const senders: [string, () => unknown, unknown][] = [
  ["login", useLogIn, { email: testEmail, password: inventedSecret }],
  ["login 2FA code", useVerifySecondFactor, inventedSecret],
  ["reset 2FA code", useVerifyResetSecondFactor, inventedSecret],
  ["reset link", useCheckRecoveryLink, inventedSecret],
  ["new password", useSetNewPassword, { password: inventedSecret }],
  [
    "change of password",
    useChangeOwnPassword,
    {
      email: testEmail,
      currentPassword: inventedSecret,
      newPassword: "another-invented-value",
    },
  ],
  [
    "registration",
    useCreateRegistration,
    { email: testEmail, password: inventedSecret },
  ],
  ["email code", useVerifyRegistration, { code: inventedSecret }],
  ["2FA setup code", useConfirmTotpSetup, codeCheck],
  ["2FA turn-off code", useTurnOffTotp, codeCheck],
];

const observers = new Set<MutationObserver>();
let queryClient: QueryClient;

function Providers({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

/** Say where the secret is: in the mutation cache or in an observer. */
function findSecretPlaces(): string[] {
  const states = queryClient.getMutationCache().getAll().map(({ state }) => state);
  const results = [...observers].map((observer) => observer.getCurrentResult());
  return [
    ...(JSON.stringify(states).includes(inventedSecret) ? ["cache"] : []),
    ...(JSON.stringify(results).includes(inventedSecret) ? ["observer"] : []),
  ];
}

/** Start the mutation of a hook; the page stays open. */
function send(useHook: () => unknown, values: unknown) {
  const { result } = renderHook(
    () => useHook() as { mutate: (values: unknown) => void },
    { wrapper: Providers },
  );
  act(() => result.current.mutate(values));
}

/** Give the status of the only mutation. */
function getStatus(): string | undefined {
  return queryClient.getMutationCache().getAll()[0]?.state.status;
}

beforeEach(() => {
  queryClient = new QueryClient();
  fakes.hasFailed = false;
  fakes.receivedValues = [];
  observers.clear();
  // An observer has no public list, so each one is noted when it starts.
  const setOptions = MutationObserver.prototype.setOptions;
  vi.spyOn(MutationObserver.prototype, "setOptions").mockImplementation(
    function (this: MutationObserver, options) {
      observers.add(this);
      return setOptions.call(this, options);
    },
  );
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("sent secrets in the memory of TanStack Query", () => {
  it.each(senders)(
    "test_secret_is_not_kept_while_running_and_after [%s]",
    async (_name, useHook, values) => {
      send(useHook, values);

      // It counts as a running change and reaches the server all the same.
      expect(hasRunningChange(queryClient.getMutationCache())).toBe(true);
      expect(findSecretPlaces()).toEqual([]);
      await waitFor(() => expect(getStatus()).toBe("success"));
      expect(findSecretPlaces()).toEqual([]);
      expect(JSON.stringify(fakes.receivedValues)).toContain(inventedSecret);
      expect(hasRunningChange(queryClient.getMutationCache())).toBe(false);
    },
  );

  it.each(senders)(
    "test_secret_is_not_kept_after_an_error [%s]",
    async (_name, useHook, values) => {
      fakes.hasFailed = true;

      send(useHook, values);
      await waitFor(() => expect(getStatus()).toBe("error"));

      expect(findSecretPlaces()).toEqual([]);
    },
  );

  it("test_setup_key_goes_to_the_page_and_not_into_the_memory", async () => {
    const showSetup = vi.fn();

    send(() => useStartTotpSetup(showSetup), undefined);
    await waitFor(() => expect(getStatus()).toBe("success"));

    expect(findSecretPlaces()).toEqual([]);
    expect(showSetup).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ secret: inventedSecret }),
    );
  });
});
