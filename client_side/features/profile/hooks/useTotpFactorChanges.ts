/**
 * Hooks that turn 2FA on and off on the profile page (SCREENS S-13; PRD
 * A-03; SECURITY §4.1; MEMORY D-292). Setup: a new TOTP factor with its
 * QR code, then a code from the app confirms it. Turning off: a current
 * code first, because Supabase Auth removes a verified factor only from
 * an `aal2` session.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ownTotpFactorQueryKey } from "@/features/profile/hooks/useOwnTotpFactor";
import { SecondFactorCodeError } from "@/features/users/login-errors";
import {
  getVerifiedTotpFactorId,
  refreshSessionBeforeSecondFactorStep,
  verifyTotpCode,
} from "@/features/users/totp-verification";
import {
  getSupabaseAuthClient,
  type SupabaseAuthClient,
} from "@/lib/supabase";
import { useSecretMutation } from "@/lib/useSecretMutation";

/** What a started setup shows: the QR code and the secret. */
export type TotpSetup = {
  /** The new factor; it stays unverified until a good code. */
  factorId: string;
  /** The QR code as an image source (`data:` URL of the SVG). */
  qrCodeImageSource: string;
  /** The secret, for apps that cannot scan the QR code. */
  secret: string;
};

/** A code check of one factor. */
export type TotpCodeCheck = {
  /** The TOTP factor. */
  factorId: string;
  /** The code from the authenticator app. */
  code: string;
};

// auth-js puts this in front of the SVG text, without encoding the SVG
// (GoTrueClient `_enroll`).
const qrCodeDataUrlPrefix = "data:image/svg+xml;utf-8,";

/**
 * Turn the QR code of Supabase Auth into an image source. An image cannot
 * run script, and every character of the SVG is encoded for the URL, so a
 * `#` in the SVG cannot cut the URL.
 *
 * @param qrCode - The QR code from `mfa.enroll`: the SVG text, with or
 *   without the `data:` prefix of auth-js.
 * @returns The `data:` URL for an `<img>`.
 */
export function buildQrCodeImageSource(qrCode: string): string {
  const svgText = qrCode.startsWith(qrCodeDataUrlPrefix)
    ? qrCode.slice(qrCodeDataUrlPrefix.length)
    : qrCode;
  return `${qrCodeDataUrlPrefix}${encodeURIComponent(svgText)}`;
}

// The status of an error without an answer: no network, or cut off by the
// time limit. The server may have done the step all the same (T-467).
const noAnswerStatus = 0;

/**
 * Give a mutation that starts the setup: a setup left half-way is removed
 * first, then a new TOTP factor is enrolled. So a factor whose enroll answer
 * got lost is gone after the next start.
 *
 * @param showSetup - Gets the setup once. The mutation never returns it,
 *   because the cache would keep the secret (MEMORY K-137).
 * @returns The TanStack Query mutation without data. Its `error` is a
 *   SecondFactorCodeError.
 */
export function useStartTotpSetup(showSetup: (setup: TotpSetup) => void) {
  return useMutation({
    mutationFn: async (): Promise<void> => {
      const supabaseAuthClient = getSupabaseAuthClient();
      await refreshSessionBeforeSecondFactorStep();
      const { data: factors, error: listError } =
        await supabaseAuthClient.mfa.listFactors();
      if (listError) {
        throw new SecondFactorCodeError(listError.status);
      }
      const unverifiedTotpFactors = factors.all.filter(
        (factor) =>
          factor.factor_type === "totp" && factor.status === "unverified",
      );
      const removals = await Promise.all(
        unverifiedTotpFactors.map((factor) =>
          supabaseAuthClient.mfa.unenroll({ factorId: factor.id }),
        ),
      );
      // A silent server would only let the user wait a second time.
      if (removals.some(({ error }) => error?.status === noAnswerStatus)) {
        throw new SecondFactorCodeError(noAnswerStatus);
      }

      const { data, error } = await supabaseAuthClient.mfa.enroll({
        factorType: "totp",
      });
      if (error) {
        throw new SecondFactorCodeError(error.status);
      }
      showSetup({
        factorId: data.id,
        qrCodeImageSource: buildQrCodeImageSource(data.totp.qr_code),
        secret: data.totp.secret,
      });
    },
  });
}

/**
 * Give a mutation that confirms the setup with a code from the app.
 *
 * @returns The TanStack Query mutation. Its `error` is a
 *   SecondFactorCodeError.
 */
export function useConfirmTotpSetup() {
  const queryClient = useQueryClient();
  return useSecretMutation(
    async ({ factorId, code }: TotpCodeCheck): Promise<void> => {
      await verifyTotpCode(getSupabaseAuthClient(), factorId, code);
    },
    {
      onSuccess: () =>
        queryClient.invalidateQueries({ queryKey: ownTotpFactorQueryKey }),
    },
  );
}

/**
 * Give a mutation that removes the factor of a cancelled setup. A failure is
 * not shown: the next setup removes the factor, and the settings then show
 * what Supabase Auth has.
 *
 * @returns The TanStack Query mutation; its variable is the factor id.
 */
export function useCancelTotpSetup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (factorId: string): Promise<void> => {
      const supabaseAuthClient = getSupabaseAuthClient();
      await refreshSessionBeforeSecondFactorStep();
      const { error } = await supabaseAuthClient.mfa.unenroll({ factorId });
      if (error && error.status !== noAnswerStatus) {
        // The answer to a good code can have been lost. 2FA is then on, and
        // the server removes the factor only for the session with the 2FA
        // step, which a refresh brings to this browser.
        await supabaseAuthClient.refreshSession();
        await supabaseAuthClient.mfa.unenroll({ factorId });
      }
    },
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ownTotpFactorQueryKey }),
  });
}

/** Tell whether the server has no such verified factor any more. */
async function isTotpFactorGone(
  supabaseAuthClient: SupabaseAuthClient,
  factorId: string,
): Promise<boolean> {
  try {
    return (await getVerifiedTotpFactorId(supabaseAuthClient)) !== factorId;
  } catch {
    return false;
  }
}

/**
 * Give a mutation that turns 2FA off: a good current code, then the
 * verified factor is removed.
 *
 * @returns The TanStack Query mutation. Its `error` is a
 *   SecondFactorCodeError.
 */
export function useTurnOffTotp() {
  const queryClient = useQueryClient();
  return useSecretMutation(
    async ({ factorId, code }: TotpCodeCheck): Promise<void> => {
      const supabaseAuthClient = getSupabaseAuthClient();
      try {
        await verifyTotpCode(supabaseAuthClient, factorId, code);
      } catch (error) {
        // An earlier try can have removed the factor without an answer. The
        // server then knows no factor to check, and no code is wrong.
        const isRefused =
          error instanceof SecondFactorCodeError &&
          error.status !== noAnswerStatus;
        if (isRefused && (await isTotpFactorGone(supabaseAuthClient, factorId))) {
          return;
        }
        throw error;
      }
      const { error } = await supabaseAuthClient.mfa.unenroll({ factorId });
      if (error && !(await isTotpFactorGone(supabaseAuthClient, factorId))) {
        throw new SecondFactorCodeError(error.status);
      }
    },
    {
      onSuccess: () =>
        queryClient.invalidateQueries({ queryKey: ownTotpFactorQueryKey }),
    },
  );
}
