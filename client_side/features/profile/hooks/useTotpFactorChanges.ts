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
import { verifyTotpCode } from "@/features/users/totp-verification";
import { getSupabaseAuthClient } from "@/lib/supabase";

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

/**
 * Give a mutation that starts the setup: a setup left half-way is removed
 * first, then a new TOTP factor is enrolled.
 *
 * @returns The TanStack Query mutation; its data is the setup. Its
 *   `error` is a SecondFactorCodeError.
 */
export function useStartTotpSetup() {
  return useMutation({
    mutationFn: async (): Promise<TotpSetup> => {
      const supabaseAuthClient = getSupabaseAuthClient();
      const { data: factors, error: listError } =
        await supabaseAuthClient.mfa.listFactors();
      if (listError) {
        throw new SecondFactorCodeError(listError.status);
      }
      const unverifiedTotpFactors = factors.all.filter(
        (factor) =>
          factor.factor_type === "totp" && factor.status === "unverified",
      );
      await Promise.all(
        unverifiedTotpFactors.map((factor) =>
          supabaseAuthClient.mfa.unenroll({ factorId: factor.id }),
        ),
      );

      const { data, error } = await supabaseAuthClient.mfa.enroll({
        factorType: "totp",
      });
      if (error) {
        throw new SecondFactorCodeError(error.status);
      }
      return {
        factorId: data.id,
        qrCodeImageSource: buildQrCodeImageSource(data.totp.qr_code),
        secret: data.totp.secret,
      };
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
  return useMutation({
    mutationFn: async ({ factorId, code }: TotpCodeCheck): Promise<void> => {
      await verifyTotpCode(getSupabaseAuthClient(), factorId, code);
    },
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ownTotpFactorQueryKey }),
  });
}

/**
 * Give a mutation that removes the unverified factor of a cancelled
 * setup. A failure is not shown: the next setup removes the factor.
 *
 * @returns The TanStack Query mutation; its variable is the factor id.
 */
export function useCancelTotpSetup() {
  return useMutation({
    mutationFn: async (factorId: string): Promise<void> => {
      await getSupabaseAuthClient().mfa.unenroll({ factorId });
    },
  });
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
  return useMutation({
    mutationFn: async ({ factorId, code }: TotpCodeCheck): Promise<void> => {
      const supabaseAuthClient = getSupabaseAuthClient();
      await verifyTotpCode(supabaseAuthClient, factorId, code);
      const { error } = await supabaseAuthClient.mfa.unenroll({ factorId });
      if (error) {
        throw new SecondFactorCodeError(error.status);
      }
    },
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ownTotpFactorQueryKey }),
  });
}
