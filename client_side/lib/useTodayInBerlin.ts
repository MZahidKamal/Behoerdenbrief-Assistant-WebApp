/**
 * Hook that gives today's date in Berlin and changes it at midnight, so a
 * page that stays open never shows the days of yesterday.
 */
import { useSyncExternalStore } from "react";

import { getTodayInBerlin } from "@/lib/berlin-date";

// How often an open page looks for a new day.
const checkIntervalMilliseconds = 60_000;

/** Look for a new day every minute and when the tab is shown again. */
function subscribeToDayChange(checkDay: () => void): () => void {
  const checkTimer = setInterval(checkDay, checkIntervalMilliseconds);
  document.addEventListener("visibilitychange", checkDay);
  return () => {
    clearInterval(checkTimer);
    document.removeEventListener("visibilitychange", checkDay);
  };
}

/** Today's date in Berlin at this moment. */
function readToday(): string {
  return getTodayInBerlin(new Date());
}

/**
 * Give today's date in Berlin. Only for parts that show after data of the
 * API came: the server has no day of the user, so the hook has no value
 * there.
 *
 * @returns The date as ISO text `YYYY-MM-DD`; React draws the part again
 *   only when the day changes.
 */
export function useTodayInBerlin(): string {
  return useSyncExternalStore(subscribeToDayChange, readToday);
}
