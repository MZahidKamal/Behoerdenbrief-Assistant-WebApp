const dayInMilliseconds = 24 * 60 * 60 * 1000;
// The clock of the containers can differ a little from this computer.
const clockDifferenceInMilliseconds = 60_000;

const berlinDate = new Intl.DateTimeFormat("de-DE", {
  timeZone: "Europe/Berlin",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
});

/**
 * Give the end dates that a trial can have when it started between two
 * moments. A trial day has exactly 24 hours (DATA_MODEL §5), and the app
 * shows the date in Berlin. Around midnight there are two right dates.
 *
 * @param startedAfter - A moment before the trial started.
 * @param startedBefore - A moment after the trial started.
 * @param trialDays - The days of the trial plan.
 * @returns One or two dates as `DD.MM.YYYY`.
 */
export function getPossibleTrialEndDates(
  startedAfter: Date,
  startedBefore: Date,
  trialDays: number,
): string[] {
  const trialLength = trialDays * dayInMilliseconds;
  return [
    ...new Set(
      [
        startedAfter.getTime() - clockDifferenceInMilliseconds,
        startedBefore.getTime() + clockDifferenceInMilliseconds,
      ].map((start) => berlinDate.format(new Date(start + trialLength))),
    ),
  ];
}
