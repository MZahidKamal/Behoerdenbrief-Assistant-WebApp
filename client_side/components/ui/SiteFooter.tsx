import Link from "next/link";
import { useTranslations } from "next-intl";

import {
  LogoMarkGradient,
  LowerBubbleShapes,
  UpperBubbleShape,
} from "@/components/ui/LogoMarkShapes";
import { SiteFooterCopyright } from "@/components/ui/SiteFooterCopyright";
import { cn } from "@/lib/class-name-merge";

// The legal pages (SCREENS S-02), in the order of site-footer v1.0.
const legalPageLinks = [
  { href: "/legal/impressum", labelKey: "impressum" },
  { href: "/legal/datenschutz", labelKey: "datenschutz" },
  { href: "/legal/agb", labelKey: "agb" },
] as const;

const footerLogoGradientId = "site-footer-logo-gradient";

/** Props of the SiteFooter component. */
export type SiteFooterProps = {
  /** The current year in Berlin, read on the server. */
  serverYear: string;
};

/**
 * The footer at the end of every page (site-footer v1.0): the still logo
 * mark, the copyright line and the links to the legal pages.
 *
 * @param props - The component props.
 * @param props.serverYear - The Berlin year of the server render.
 * @returns The page footer.
 */
export function SiteFooter({ serverYear }: SiteFooterProps) {
  const translateSiteFooter = useTranslations("siteFooter");

  // The content has the width and the side padding of the header, so their
  // edges line up. Below 768px two rows on the left, from 768px one row
  // (spec.md §2, §3). The footer has no background of its own.
  return (
    <footer className="site-footer-line relative">
      <div
        className={cn(
          "mx-auto flex w-full max-w-[1180px] flex-col gap-3 px-4 py-6",
          "md:flex-row md:items-center md:justify-between md:gap-6 md:px-6",
          "md:py-7 lg:px-10",
        )}
      >
        <p className="flex items-start gap-2 text-small font-normal text-subtle-foreground">
          {/* Decorative, 20px, without motion, spark and glow (design.html). */}
          <svg
            width="20"
            height="20"
            viewBox="0 0 32 32"
            aria-hidden="true"
            className="shrink-0"
          >
            <LogoMarkGradient gradientId={footerLogoGradientId} />
            <UpperBubbleShape gradientId={footerLogoGradientId} />
            <LowerBubbleShapes gradientId={footerLogoGradientId} />
          </svg>
          <SiteFooterCopyright serverYear={serverYear} />
        </p>
        <nav aria-label={translateSiteFooter("navigationLabel")}>
          <ul className="flex flex-wrap items-center gap-x-5 gap-y-1 text-small">
            {legalPageLinks.map(({ href, labelKey }) => (
              <li key={href}>
                {/* German in both UI languages; 44 × 44px on touch. */}
                <Link
                  href={href}
                  lang="de"
                  className="footer-link tap-target justify-center pointer-coarse:min-w-11"
                >
                  {translateSiteFooter(labelKey)}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </footer>
  );
}
