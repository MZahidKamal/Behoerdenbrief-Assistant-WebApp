import { useTranslations } from "next-intl";

import { LanguageSwitch } from "@/components/ui/LanguageSwitch";
import { SiteHeaderHomeLink } from "@/components/ui/SiteHeaderHomeLink";
import { SiteHeaderLogoMark } from "@/components/ui/SiteHeaderLogoMark";
import { ThemeSwitch } from "@/components/ui/ThemeSwitch";
import { LogoutArea } from "@/features/users/components/LogoutArea";
import { LogoutButton } from "@/features/users/components/LogoutButton";
import { cn } from "@/lib/class-name-merge";

/**
 * Top bar with the logo mark and the app name, the Logout button (only
 * while logged in)
 * and the language and theme switches, shown above every
 * page. The name comes from the message file of the current UI language.
 *
 * @returns The page header.
 */
export function SiteHeader() {
  const translateLayout = useTranslations("layout");
  const appName = translateLayout("appName");
  // The last word of the name is the accent word (site-header v2.1
  // spec.md §2), the same rule as the page titles (DESIGN_HANDOFF §5).
  const lastSpaceIndex = appName.lastIndexOf(" ");
  const leadingWords = appName.slice(0, lastSpaceIndex);
  const accentWord = appName.slice(lastSpaceIndex + 1);

  // Site-header v2.1 spec.md §2: a 64px glass bar with a glowing hairline;
  // content up to 1180px with the page padding 16 / 24 / 40px, the same
  // column as the main area (TASKS T-439). Left the logo mark and the app
  // name, right Log out, the language switch and the theme switch
  // (DESIGN_HANDOFF §7.1). LogoutArea is a Client Component; the header
  // stays rendered on the server and is passed in as children.
  return (
    <LogoutArea>
      <header className="closes-open-menu-on-click glass-bar relative z-20 h-16">
        <div
          className={cn(
            "mx-auto flex h-full w-full max-w-[1180px] items-center",
            "justify-between gap-3 px-4 md:px-6 lg:px-10",
          )}
        >
          {/* The logo and the name are one link; its accessible name is the
              sr-only copy of the name (site-header v2.2 spec.md §3). */}
          <SiteHeaderHomeLink>
            <SiteHeaderLogoMark />
            {/* The German name (lang="de") is one text for screen
                readers; the visible copy, in the serif with the italic
                accent word, stacks on two lines below 768px. */}
            <p lang="de" className="min-w-0 select-none">
              <span className="sr-only">{appName}</span>
              <span
                aria-hidden="true"
                className={cn(
                  "flex flex-col font-serif text-[19px] leading-[0.95]",
                  "tracking-[-0.02em] text-foreground md:flex-row",
                  "md:items-baseline md:gap-[0.28em] md:text-[23px]",
                  "md:leading-none",
                )}
              >
                <span>{leadingWords}</span>
                <em className="pr-[0.08em] italic text-accent-gradient">
                  {accentWord}
                </em>
              </span>
            </p>
          </SiteHeaderHomeLink>
          {/* The Logout button shows only while a user is logged in. */}
          <div className="flex flex-none items-center gap-1 md:gap-1.5">
            <LogoutButton />
            <LanguageSwitch />
            <ThemeSwitch />
          </div>
        </div>
      </header>
      {/* The glowing hairline right under the 64px header, across the
          whole width; decorative, its own element after the header
          (site-header v2.1 design.html `glass-bar::after`, TASKS T-439). */}
      <div
        aria-hidden="true"
        data-slot="site-header-hairline"
        className="header-hairline absolute inset-x-0 top-16 z-20 h-px"
      />
    </LogoutArea>
  );
}
