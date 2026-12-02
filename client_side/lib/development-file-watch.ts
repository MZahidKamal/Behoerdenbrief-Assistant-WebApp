/**
 * File polling for the development server in Docker (ARCHITECTURE §12.3,
 * MEMORY D-126). Docker Desktop on Windows does not pass file change events
 * into a container, so the client container sets a variable and Turbopack
 * checks the files at a fixed interval. Without the variable, Next.js keeps
 * its normal file events (native `npm run dev`, Netlify).
 */

/** Name of the variable that turns on file polling for the development server. */
export const DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_VARIABLE_NAME =
  "DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS";

// The allowed interval in milliseconds. The lower limit stops a wrong value
// from keeping the processor busy; the upper limit keeps changes visible soon.
const MINIMUM_POLL_INTERVAL_IN_MILLISECONDS = 100;
const MAXIMUM_POLL_INTERVAL_IN_MILLISECONDS = 60000;

// Only digits: no sign, no decimal point, no spaces, no exponent.
const WHOLE_NUMBER_PATTERN = /^\d+$/;

/**
 * Read how often the development server checks the files for changes.
 *
 * @param pollIntervalText - The value of DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS,
 *   or undefined when the variable is not set.
 * @returns The interval in milliseconds, or undefined for no polling.
 * @throws Error when the value is not a whole number from 100 to 60000.
 */
export function getDevelopmentFileWatchPollIntervalInMilliseconds(
  pollIntervalText: string | undefined,
): number | undefined {
  // No variable: no polling.
  if (pollIntervalText === undefined) {
    return undefined;
  }

  // Check the text first, so values like "1e3" or " 1000" are refused.
  // A wrong value stops the start, so a mistake never stays hidden.
  const pollIntervalInMilliseconds = Number(pollIntervalText);
  if (
    !WHOLE_NUMBER_PATTERN.test(pollIntervalText) ||
    pollIntervalInMilliseconds < MINIMUM_POLL_INTERVAL_IN_MILLISECONDS ||
    pollIntervalInMilliseconds > MAXIMUM_POLL_INTERVAL_IN_MILLISECONDS
  ) {
    throw new Error(
      `${DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_VARIABLE_NAME} must be a whole number from ${MINIMUM_POLL_INTERVAL_IN_MILLISECONDS} to ${MAXIMUM_POLL_INTERVAL_IN_MILLISECONDS}.`,
    );
  }
  return pollIntervalInMilliseconds;
}
