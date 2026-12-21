"use client";

import { MonitorIcon, MoonIcon, SunIcon, type LucideIcon } from "lucide-react";
import { useTranslations } from "next-intl";

import { buttonVariants } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/class-name-merge";
import {
  useThemePreference,
  type ThemePreference,
} from "@/lib/ThemePreferenceProvider";

// The menu items in their order (Design System v2.1 §3.1). Each value is
// also the message key of its name.
const themePreferenceChoices: ThemePreference[] = ["light", "dark", "system"];

// The icon of each choice; the Record type makes TypeScript fail when a
// choice has no icon.
const themePreferenceIcons: Record<ThemePreference, LucideIcon> = {
  light: SunIcon,
  dark: MoonIcon,
  system: MonitorIcon,
};

/**
 * Menu to choose the Light, Dark or System theme (TASKS T-437, Design
 * System v2.1 §3.1). It sits in the site header after the language
 * switch; the choice is stored per browser (MEMORY D-294).
 *
 * @returns The theme switch.
 */
export function ThemeSwitch() {
  const translateThemeSwitch = useTranslations("themeSwitch");
  const { themePreference, setThemePreference } = useThemePreference();

  // Before hydration the choice is not known: the trigger keeps its size,
  // shows no icon and is named by the menu label (MEMORY D-297 Q8 A).
  // Afterwards it shows the icon of the choice and is named "Theme: Dark"
  // after the choice, also for System (not the system's own setting).
  const CurrentThemeIcon =
    themePreference === undefined
      ? undefined
      : themePreferenceIcons[themePreference];
  const triggerLabel =
    themePreference === undefined
      ? translateThemeSwitch("menuLabel")
      : translateThemeSwitch("triggerLabel", {
          name: translateThemeSwitch(themePreference),
        });

  // Trigger: a square, borderless ghost button (site-header v2.1 spec.md
  // §2, TASKS T-439), a 32 px header control with a 15 px icon in
  // --muted-foreground (--foreground on hover), 44 px on touch screens
  // (DESIGN_HANDOFF §5).
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={triggerLabel}
        className={cn(
          buttonVariants({ variant: "ghost", size: "sm" }),
          "size-8 px-0 text-muted-foreground hover:text-foreground",
          "pointer-coarse:size-11",
        )}
      >
        {CurrentThemeIcon && (
          <CurrentThemeIcon aria-hidden="true" className="size-[15px]" />
        )}
      </DropdownMenuTrigger>

      {/* Menu: one radio item per choice with its icon and name; the
          check mark shows the current one. The menu closes after a
          choice. */}
      <DropdownMenuContent align="end">
        <DropdownMenuLabel>{translateThemeSwitch("menuLabel")}</DropdownMenuLabel>
        <DropdownMenuRadioGroup
          aria-label={translateThemeSwitch("menuLabel")}
          value={themePreference ?? null}
          onValueChange={(chosenThemePreference: ThemePreference) => {
            setThemePreference(chosenThemePreference);
          }}
        >
          {themePreferenceChoices.map((choice) => {
            const ChoiceIcon = themePreferenceIcons[choice];
            return (
              <DropdownMenuRadioItem key={choice} value={choice} closeOnClick>
                <ChoiceIcon aria-hidden="true" />
                {translateThemeSwitch(choice)}
              </DropdownMenuRadioItem>
            );
          })}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
