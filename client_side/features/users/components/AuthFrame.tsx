/**
 * Frame of the auth pages (S-03 v2.1 `spec.md` §2): from 1024px two
 * columns, the tagline and the numbered points on the left and the glass
 * card with the page content on the right; below 1024px one centred
 * column of at most 480px, with the tagline and the points above the
 * card. The legal links are centred under both. The language switch is
 * in the site header of the root layout. Each auth page renders the frame
 * itself, so the login and register pages can hide the whole frame until
 * the login status is known (MEMORY D-237).
 */
import Link from "next/link";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Card } from "@/components/ui/card";
import { splitTextAfterLastComma } from "@/lib/accent-text-split";

// The decorative orbit rings, from the inside out, with falling opacity
// (S-03 v2.1 design.html `orbit-rings`).
const orbitRings = [
  { radius: 80, strokeOpacity: 0.4 },
  { radius: 140, strokeOpacity: 0.32 },
  { radius: 200, strokeOpacity: 0.24 },
  { radius: 260, strokeOpacity: 0.17 },
  { radius: 320, strokeOpacity: 0.11 },
] as const;

// The three short points under the tagline (SCREENS S-03), in order.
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
 * The frame around every auth page: the tagline with the points, the
 * glass card with the page, and the legal links under both.
 *
 * @param props - The component props.
 * @param props.children - The auth page content, for example the form.
 * @returns The tagline column, the glass card and the legal links.
 */
export function AuthFrame({ children }: AuthFrameProps) {
  const translateAuthLayout = useTranslations("authLayout");
  // The text after the comma is the accent (spec.md §2); no extra key.
  const taglineParts = splitTextAfterLastComma(translateAuthLayout("tagline"));

  return (
    // The root layout gives the 1180px width with its padding and 24px
    // (32px from 1024px) above and below; the frame adds the rest of
    // design.html: 32 / 48 / 72px above the grid, 40px (72px from
    // 1024px) below it, and 8px above the legal links.
    <div className="flex flex-col gap-2 pt-2 md:pt-6 lg:pt-10">
      {/* Two columns 1.1fr and .9fr with a 56px gap from 1024px; below
          one centred column of at most 480px. */}
      <div className="grid items-center gap-8 pb-10 max-lg:justify-items-center lg:grid-cols-[1.1fr_.9fr] lg:gap-14 lg:pb-18">
        <div className="w-full max-w-120 lg:max-w-none">
          {/* The rings sit behind the tagline; "isolate" keeps them above
              the page background. */}
          <section
            data-slot="auth-intro"
            className="relative isolate grid gap-5 lg:gap-6"
          >
            {/* Decoration only, from 768px (spec.md §2). */}
            <svg
              aria-hidden="true"
              data-slot="orbit-rings"
              className="pointer-events-none absolute -right-16 -bottom-16 -z-10 hidden size-105 md:block"
              viewBox="0 0 400 400"
            >
              {orbitRings.map(({ radius, strokeOpacity }) => (
                <circle
                  key={radius}
                  cx="400"
                  cy="400"
                  r={radius}
                  fill="none"
                  stroke="var(--accent-text)"
                  strokeOpacity={strokeOpacity}
                  strokeWidth="1"
                />
              ))}
            </svg>
            <p
              data-slot="auth-tagline"
              className="max-w-130 text-display text-foreground"
            >
              {taglineParts.leadText}
              {taglineParts.accentText !== null && (
                <em className="accent-word">{taglineParts.accentText}</em>
              )}
            </p>
            {/* From 1024px a list with 1px lines; below one wrapping row
                without lines. The numbers are 11px Geist Mono, the texts
                14px (design.html). */}
            <ol
              data-slot="auth-points"
              className="grid max-w-110 text-body max-lg:flex max-lg:flex-wrap max-lg:gap-x-5"
            >
              {infoPointKeys.map((infoPointKey, infoPointIndex) => (
                <li
                  key={infoPointKey}
                  className="flex items-center gap-3.5 border-t border-border py-2.5 max-lg:border-t-0 max-lg:py-0 lg:py-3"
                >
                  <span className="font-mono text-[11px] leading-4 text-accent-text">
                    {String(infoPointIndex + 1).padStart(2, "0")}
                  </span>
                  <span className="text-muted-foreground">
                    {translateAuthLayout(infoPointKey)}
                  </span>
                </li>
              ))}
            </ol>
          </section>
        </div>

        {/* The glass card with the page content, for example the login
            form; padding 24px, 32px from 768px. */}
        <Card
          variant="glass"
          className="w-full max-w-120 gap-0 px-6 md:px-8 lg:max-w-none"
        >
          {children}
        </Card>
      </div>

      {/* The legal links, centred under the grid: 12px, German in both UI
          languages, at least 44 × 44px on touch screens (spec.md §2). */}
      <nav aria-label={translateAuthLayout("footerNavigationLabel")}>
        <ul className="flex flex-wrap justify-center gap-5 text-caption">
          {legalPageLinks.map(({ href, labelKey }) => (
            <li key={href}>
              <Link
                href={href}
                lang="de"
                className="tap-target justify-center rounded-[4px] text-subtle-foreground underline-offset-3 hover:text-foreground hover:underline pointer-coarse:min-w-11"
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
