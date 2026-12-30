/**
 * Hooks that forget secrets, such as a typed password, when the user leaves
 * the page (MEMORY K-136, K-137). With Cache Components, Next.js keeps the
 * page before hidden in the document with its fields and its state, so
 * without this a secret would stay there.
 */
import { useLayoutEffect, useRef } from "react";

/**
 * Do something when the user leaves the page: another page of the app opens,
 * the component is removed, or the browser leaves the app (it can keep the
 * page in memory for "Back"). Another browser tab or another app is not
 * leaving.
 *
 * @param onLeave - Runs in the same step in which React hides or removes the
 *   component; always the function of the newest render.
 */
export function useOnPageLeave(onLeave: () => void): void {
  const onLeaveRef = useRef(onLeave);
  useLayoutEffect(() => {
    onLeaveRef.current = onLeave;
  });

  useLayoutEffect(() => {
    const leavePage = () => onLeaveRef.current();
    window.addEventListener("pagehide", leavePage);
    // React runs this clean-up when it hides or removes the component.
    return () => {
      window.removeEventListener("pagehide", leavePage);
      leavePage();
    };
  }, []);
}

/**
 * Empty the secrets of a form that was sent when the user leaves the page,
 * however the request ended. Until then they stay, so a second try after an
 * error works, and nobody sees an empty field before the next page. A form
 * that was never sent keeps its values.
 *
 * @param clearSecrets - Empties the secret values; `setValue` of
 *   react-hook-form changes its state and the field together.
 * @param sentRequest - The mutation that sends the form; `isIdle` is true
 *   before the form was sent.
 */
export function useClearSecretsOnLeave(
  clearSecrets: () => void,
  { isIdle }: { isIdle: boolean },
): void {
  // It stays true when the form resets its mutation later.
  const hasBeenSentRef = useRef(false);
  useLayoutEffect(() => {
    if (!isIdle) {
      hasBeenSentRef.current = true;
    }
  }, [isIdle]);

  useOnPageLeave(() => {
    if (hasBeenSentRef.current) {
      clearSecrets();
    }
  });
}
