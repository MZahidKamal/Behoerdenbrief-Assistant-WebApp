/**
 * Data of the logged-in user that is not in the TanStack Query cache, for
 * example chosen files. AuthSessionProvider removes it together with the
 * cache: on logout, at the end of a session and when the user changes, also
 * when this happens in another tab (MEMORY D-146).
 */

const sessionDataCleanups = new Set<() => void>();

/**
 * Add a function that removes data of the user. A feature calls this once,
 * where it keeps the data.
 *
 * @param cleanUp - Removes the data at once; it must not throw.
 * @returns A function that takes it away again.
 */
export function registerSessionDataCleanup(cleanUp: () => void): () => void {
  sessionDataCleanups.add(cleanUp);
  return () => {
    sessionDataCleanups.delete(cleanUp);
  };
}

/** Remove the data of the user everywhere. Only AuthSessionProvider calls it. */
export function runSessionDataCleanups(): void {
  for (const cleanUp of sessionDataCleanups) {
    cleanUp();
  }
}
