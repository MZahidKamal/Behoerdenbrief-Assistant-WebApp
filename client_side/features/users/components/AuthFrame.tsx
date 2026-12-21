/**
 * Frame of the auth pages (S-03 v1.0 `spec.md` §3.1): one floating card
 * with the MidnightPanel info panel and the form column, and the legal
 * links centred under the card. The panel is a band above the form below
 * 1024px and a column on the left from 1024px. The language switch
 * is already in the site header of the root layout. Each auth page
 * renders the frame itself, so the login and register pages can hide the
 * whole frame until the login status is known (MEMORY D-237).
 */
import Link from "next/link";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Card } from "@/components/ui/card";
import { MidnightPanel } from "@/components/ui/MidnightPanel";

// The three short points of the info panel (SCREENS S-03), in order.
const infoPointKeys = [
  "pointBengaliHelp",
  "pointPrivacy",
  "pointEuData",
] as const;

// The legal pages in the links under the card (SCREENS S-02).
const legalPageLinks = [
  { href: "/legal/impressum", labelKey: "footerImpressum" },
  { href: "/legal/datenschutz", labelKey: "footerDatenschutz" },
  { href: "/legal/agb", labelKey: "footerAgb" },
] as const;

/** Props of the AuthFrame component. */
export type AuthFrameProps = {
  /** The auth page content, for example the register form. */
  children: ReactNode;
};

/**
 * The card frame around every auth page, with the legal links under it.
 *
 * @param props - The component props.
 * @param props.children - The auth page content, for example the form.
 * @returns The card with the info panel and the form column, and the legal
 *   links.
 */
export function AuthFrame({ children }: AuthFrameProps) {
  const translateAuthLayout = useTranslations("authLayout");

  return (
    // The root layout gives 24px (32px from 1024px) above and below; the
    // frame adds the rest: 40px above the card from 768px, 56px from
    // 1024px, and 32px below on small screens (S-03 spec.md §3.1).
    <div className="flex flex-col gap-5 pb-2 md:pt-4 lg:pt-6 lg:pb-0">
      {/* One floating card, 400px wide below 1024px, 760px from 1024px
          and 800px from 1280px. */}
      <Card
        variant="floating"
        className="mx-auto w-full max-w-100 gap-0 py-0 lg:max-w-190 lg:flex-row xl:max-w-200"
      >
        {/* Info panel: a band above the form below 1024px, a 320px column
            from 1024px and a 360px column from 1280px. The card clips the
            corners, so the panel has none of its own. */}
        <MidnightPanel className="min-h-0 gap-0 rounded-none px-6 py-5 lg:w-80 lg:flex-none lg:px-8 lg:py-10 xl:w-90">
          {/* 17px has no type token: text-lead is 16/24px (spec.md §5.3).
              In Bengali the line height is the next whole pixel at or
              above 1.6 of the size: 28px and 39px (DESIGN_HANDOFF §5). */}
          <p className="text-[17px] leading-6.5 font-medium lg:text-2xl lg:leading-9 [&:lang(bn)]:leading-7 lg:[&:lang(bn)]:leading-9.75">
            {translateAuthLayout("tagline")}
          </p>
          {/* The numbers 01 to 03 replace the check icons. Below 1024px the
              points share one wrapping row; numbers and texts stay at
              14px, because content text is never smaller
              (DESIGN_HANDOFF §4). */}
          <ol className="flex flex-wrap gap-x-3.5 gap-y-1.5 lg:mt-4.5 lg:flex-col lg:gap-3">
            {infoPointKeys.map((infoPointKey, infoPointIndex) => (
              <li
                key={infoPointKey}
                className="flex items-baseline gap-1.5 lg:gap-3.5"
              >
                <span className="text-small font-medium text-accent-text tabular-nums lg:text-xl lg:leading-6.5">
                  {String(infoPointIndex + 1).padStart(2, "0")}
                </span>
                <span className="text-small text-muted-foreground lg:text-body lg:text-foreground">
                  {translateAuthLayout(infoPointKey)}
                </span>
              </li>
            ))}
          </ol>
        </MidnightPanel>

        {/* Form column: the page content, for example the login form. */}
        <div className="flex-1 p-6 md:p-8 lg:p-10">{children}</div>
      </Card>

      {/* The legal links, centred under the card. */}
      <nav aria-label={translateAuthLayout("footerNavigationLabel")}>
        <ul className="flex flex-wrap justify-center gap-4 text-small">
          {legalPageLinks.map(({ href, labelKey }) => (
            <li key={href}>
              <Link
                href={href}
                className="text-muted-foreground underline underline-offset-2 hover:text-foreground"
              >
                {translateAuthLayout(labelKey)}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}
