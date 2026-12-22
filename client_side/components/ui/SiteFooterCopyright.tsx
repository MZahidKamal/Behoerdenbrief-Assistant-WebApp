"use client";

import { useTranslations } from "next-intl";
import { useSyncExternalStore } from "react";

import { getCurrentYearInBerlin } from "@/lib/berlin-date";

/** Props of the SiteFooterCopyright component. */
export type SiteFooterCopyrightProps = {
  /** The Berlin year that the server wrote into the HTML. */
  serverYear: string;
};

// The clock sends no event, so there is nothing to subscribe to. The year
// is read again on every render.
const subscribeToNothing = () => () => {};

const getBrowserYear = () => getCurrentYearInBerlin(new Date());

/**
 * The copyright line of the site footer with the current year in Berlin.
 * The first browser render uses the year of the server HTML, so React sees
 * no difference; right after it the browser clock counts (TASKS T-454).
 * The visual tests stop that clock, so their footer has a fixed year.
 *
 * @param props - The component props.
 * @param props.serverYear - The Berlin year of the server render.
 * @returns The copyright line.
 */
export function SiteFooterCopyright({ serverYear }: SiteFooterCopyrightProps) {
  const translateSiteFooter = useTranslations("siteFooter");
  const translateLayout = useTranslations("layout");
  const currentYear = useSyncExternalStore(
    subscribeToNothing,
    getBrowserYear,
    () => serverYear,
  );

  return (
    <span data-slot="site-footer-copyright">
      {translateSiteFooter.rich("copyrightText", {
        year: currentYear,
        appName: translateLayout("appName"),
        german: (chunks) => <span lang="de">{chunks}</span>,
      })}
    </span>
  );
}
