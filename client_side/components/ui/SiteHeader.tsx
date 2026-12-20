import { useTranslations } from "next-intl";

import { LanguageSwitch } from "@/components/ui/LanguageSwitch";
import { ThemeSwitch } from "@/components/ui/ThemeSwitch";
import { LogoutArea } from "@/features/users/components/LogoutArea";
import { LogoutButton } from "@/features/users/components/LogoutButton";
import { cn } from "@/lib/class-name-merge";

/**
 * Top bar with the app name, the Logout button (only while logged in)
 * and the language and theme switches, shown above every
 * page. The name comes from the message file of the current UI language.
 *
 * @returns The page header.
 */
export function SiteHeader() {
  const translateLayout = useTranslations("layout");

  // The app name is a plain word mark for now (UI_DESIGN §18.1). The
  // language switch sits on the right (UI_DESIGN §7.4, §14), the theme
  // switch right after it (DESIGN_HANDOFF §7.1, TASKS T-437).
  // Sizes from the site header design (v2.0 spec.md §2): 64px high, content
  // up to 1280px. The app name is German (lang="de") and may wrap on
  // phones. LogoutArea is a Client Component; the header stays rendered
  // on the server and is passed in as children.
  return (
    <LogoutArea>
      <header className="h-16 border-b border-border bg-card">
        <div
          className={cn(
            "mx-auto flex h-full w-full max-w-7xl items-center",
            "justify-between gap-3 px-4 md:px-6 lg:px-8",
          )}
        >
          <p
            lang="de"
            className={cn(
              "min-w-0 text-[15px] leading-5 font-semibold tracking-[-0.01em]",
              "text-foreground md:text-base",
            )}
          >
            {translateLayout("appName")}
          </p>
          {/* The Logout button shows only while a user is logged in. */}
          <div className="flex flex-none items-center gap-1 md:gap-3">
            <LogoutButton />
            <LanguageSwitch />
            <ThemeSwitch />
          </div>
        </div>
      </header>
    </LogoutArea>
  );
}
