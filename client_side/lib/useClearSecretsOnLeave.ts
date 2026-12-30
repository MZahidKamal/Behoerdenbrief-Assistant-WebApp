/**
 * Hook that empties typed secrets, such as a password, when the user leaves
 * the page of a form that was sent (MEMORY K-136). With Cache Components,
 * Next.js keeps the page before hidden in the document with its fields and
 * its state, so without this a typed password would stay there.
 */
import { useLayoutEffect, useRef } from "react";

/** The part of a TanStack Query mutation that the hook reads. */
type SentRequestState = {
  /** True before the form was sent. */
  isIdle: boolean;
  /** True after the request failed. */
  isError: boolean;
};

/**
 * Empty the secrets of a sent form in the same step in which React hides or
 * removes it, so nobody sees an empty field before the next page.
 *
 * A form that was not sent, or whose request failed, keeps its values. A
 * request that still runs counts as sent: after the page is hidden, the form
 * is not told how the request ended.
 *
 * @param clearSecrets - Empties the secret values; `setValue` of
 *   react-hook-form changes its state and the field together.
 * @param sentRequest - The mutation that sends the form.
 */
export function useClearSecretsOnLeave(
  clearSecrets: () => void,
  { isIdle, isError }: SentRequestState,
): void {
  const clearWhenLeftRef = useRef<(() => void) | null>(null);

  // Always the values of the newest render.
  useLayoutEffect(() => {
    clearWhenLeftRef.current = isIdle || isError ? null : clearSecrets;
  });

  // React runs this clean-up when it hides or removes the form.
  useLayoutEffect(
    () => () => {
      clearWhenLeftRef.current?.();
    },
    [],
  );
}
