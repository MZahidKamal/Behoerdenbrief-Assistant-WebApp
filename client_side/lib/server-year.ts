import { cacheLife } from "next/cache";

import { getCurrentYearInBerlin } from "@/lib/berlin-date";

/**
 * Give the year in Berlin for the server HTML of the site footer. Next.js
 * allows the clock in a prerendered layout only inside a cached function,
 * so the value is read again about once an hour. At the turn of the year
 * the HTML can be old for a short time; the browser clock corrects it right
 * after hydration (SiteFooterCopyright, TASKS T-454).
 *
 * @returns The Berlin year, for example `2026`.
 */
export async function getServerYearInBerlin(): Promise<string> {
  "use cache";
  cacheLife("hours");
  return getCurrentYearInBerlin(new Date());
}
