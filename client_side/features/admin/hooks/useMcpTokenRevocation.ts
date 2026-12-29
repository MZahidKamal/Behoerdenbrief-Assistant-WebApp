/**
 * Hook with the question before an MCP access token ends for ever (SCREENS
 * S-23): which token it is about, if the request runs, and its error.
 */
import { useRef, useState } from "react";

import type { McpAccessToken } from "@/features/admin/admin-list-types";
import {
  useRevokeMcpAccessToken,
  type RevokeEnd,
} from "@/features/admin/hooks/useMcpAccessTokenRequests";
import { isAnswerLost } from "@/features/admin/mcp-access-token-rules";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";

/** What the hook needs from the page. */
type McpTokenRevocationOptions = {
  /** Loads the shown list again. */
  reloadTokens: () => Promise<void>;
  /** Called after the question closed with a revoked token. */
  onRevoked: (revokeEnd: RevokeEnd, token: McpAccessToken) => void;
  /** Called after "Cancel" or Escape. */
  onCancelled: (token: McpAccessToken) => void;
};

/**
 * Give the state of the question.
 *
 * @param options - See {@link McpTokenRevocationOptions}.
 * @returns `target` (the token of the open question, or null), `isRunning`,
 *   `error` (or null), and the functions `ask`, `confirm` and `cancel`.
 */
export function useMcpTokenRevocation({
  reloadTokens,
  onRevoked,
  onCancelled,
}: McpTokenRevocationOptions) {
  const revokeMutation = useRevokeMcpAccessToken();
  // The question keeps its own copy, so a new list from the server never
  // changes which token is revoked.
  const [target, setTarget] = useState<McpAccessToken | null>(null);
  const [isRunning, setIsRunning] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // Stops a second click before the next render.
  const isRunningRef = useRef(false);

  /** Open the question for one token. */
  function ask(token: McpAccessToken) {
    setError(null);
    setTarget(token);
  }

  /** Close the question without a request, never while one runs. */
  function cancel() {
    if (target === null || isRunningRef.current) {
      return;
    }
    setTarget(null);
    onCancelled(target);
  }

  /** Revoke the token. After an error the question stays open. */
  async function confirm(): Promise<void> {
    if (target === null || isRunningRef.current) {
      return;
    }
    isRunningRef.current = true;
    setIsRunning(true);
    setError(null);
    try {
      const revokeEnd = await revokeMutation.mutateAsync(target.id);
      // The page shows the new state before the question closes.
      await reloadTokens();
      setTarget(null);
      onRevoked(revokeEnd, target);
    } catch (revokeError) {
      setError(revokeError);
      if (isAnswerLost(revokeError)) {
        // The token may be revoked now, so the list must tell the truth.
        void reloadTokens();
      }
    } finally {
      isRunningRef.current = false;
      setIsRunning(false);
    }
  }

  // After a 401 or for a deleted account the login page loads.
  const shownError =
    isEndedSessionError(error) || isAccountDeletedError(error) ? null : error;
  return { target, isRunning, error: shownError, ask, confirm, cancel };
}
