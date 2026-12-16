/**
 * Frame of the auth pages (SCREENS §4, UI_DESIGN §7.4): on desktop a
 * calm info column on the left and the form column on the right; on
 * tablet and phone only the form column, centered. The language switch
 * is already in the site header of the root layout. Each auth page
 * renders the frame itself, so the login and register pages can hide the
 * whole frame until the login status is known (MEMORY D-237).
 */
import { Check } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

// The three short points of the info column (SCREENS S-03), in order.
const infoPointKeys = [
  "pointBengaliHelp",
  "pointPrivacy",
  "pointEuData",
] as const;

// The legal pages in the footer of the form column (SCREENS S-02).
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
 * The two-column frame around every auth page.
 *
 * @param props - The component props.
 * @param props.children - The auth page content, for example the form.
 * @returns The info column and the form column with the footer links.
 */
export function AuthFrame({ children }: AuthFrameProps) {
  const translateAuthLayout = useTranslations("authLayout");

  return (
    <div className="grid gap-8 lg:grid-cols-2 lg:gap-12">
      {/* Info column: only on desktop, on the calm secondary colour. */}
      <div className="hidden rounded-lg bg-secondary p-8 text-secondary-foreground lg:flex lg:flex-col lg:gap-6">
        <p className="text-h2">{translateAuthLayout("tagline")}</p>
        <ul className="flex flex-col gap-3">
          {infoPointKeys.map((infoPointKey) => (
            <li key={infoPointKey} className="flex items-center gap-3 text-body">
              <Check aria-hidden="true" className="size-5 shrink-0 text-primary" />
              {translateAuthLayout(infoPointKey)}
            </li>
          ))}
        </ul>
      </div>

      {/* Form column: at most 440px wide, centered on small screens. */}
      <div className="mx-auto flex w-full max-w-[440px] flex-col gap-8">
        {children}
        <nav aria-label={translateAuthLayout("footerNavigationLabel")}>
          <ul className="flex flex-wrap gap-4 text-small">
            {legalPageLinks.map(({ href, labelKey }) => (
              <li key={href}>
                <Link
                  href={href}
                  className="text-muted-foreground underline underline-offset-4 hover:text-foreground"
                >
                  {translateAuthLayout(labelKey)}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </div>
  );
}
