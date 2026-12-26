"use client";

/**
 * The deadline of a letter in words, with its date (PRD E-07, UI_DESIGN
 * §3.3, §9.3). It is always amber and never red: a deadline should help and
 * not frighten.
 */
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/Badge";
import { countCalendarDays } from "@/lib/calendar-days";
import { formatIsoDateAsGermanDate } from "@/lib/german-date";
import { useTodayInBerlin } from "@/lib/useTodayInBerlin";

/** The props of {@link DeadlineBadge}. */
export type DeadlineBadgeProps = {
  /** The last day as ISO text `YYYY-MM-DD`. */
  deadline: string;
};

/**
 * The badge with the days that are left, "today", "tomorrow", or a calm text
 * for a date in the past. The days are calendar days in Berlin.
 *
 * @param props - See {@link DeadlineBadgeProps}.
 * @returns The badge element.
 */
export function DeadlineBadge({ deadline }: DeadlineBadgeProps) {
  const translateDeadline = useTranslations("deadline");
  const dayCount = countCalendarDays(useTodayInBerlin(), deadline);

  /** Say in words how far away the last day is. */
  function getDeadlineText(): string {
    if (dayCount < 0) {
      return translateDeadline("pastText");
    }
    if (dayCount === 0) {
      return translateDeadline("todayText");
    }
    if (dayCount === 1) {
      return translateDeadline("tomorrowText");
    }
    return translateDeadline("daysLeftText", { count: dayCount });
  }

  return (
    <Badge variant="deadline">
      <span>
        {getDeadlineText()} · {formatIsoDateAsGermanDate(deadline)}
      </span>
    </Badge>
  );
}
