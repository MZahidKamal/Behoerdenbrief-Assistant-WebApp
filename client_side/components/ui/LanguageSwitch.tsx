"use client";

import { cn } from "@/lib/class-name-merge";
import { ChevronDownIcon, LoaderCircle } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useTransition, type ComponentType } from "react";

import { buttonVariants } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  BangladeshFlagIcon,
  UnitedKingdomFlagIcon,
  type FlagIconProps,
} from "@/components/ui/FlagIcons";
import { saveLocaleChoiceInCookie } from "@/i18n/locale-cookie-action";
import { supportedLocales, type SupportedLocale } from "@/i18n/locale-settings";

// What the switch shows for one language: the flag and the message keys
// of the full name and the short code (MEMORY D-140).
type LanguageChoice = {
  FlagIcon: ComponentType<FlagIconProps>;
  nameKey: "englishOption" | "bengaliOption";
  shortCodeKey: "englishShortCode" | "bengaliShortCode";
};

// One entry per supported language. The Record type makes TypeScript
// fail when a new language is added without an entry here.
const languageChoices: Record<SupportedLocale, LanguageChoice> = {
  en: {
    FlagIcon: UnitedKingdomFlagIcon,
    nameKey: "englishOption",
    shortCodeKey: "englishShortCode",
  },
  bn: {
    FlagIcon: BangladeshFlagIcon,
    nameKey: "bengaliOption",
    shortCodeKey: "bengaliShortCode",
  },
};

/**
 * Dropdown to switch between the English and the Bengali UI
 * (UI_DESIGN §14). The choice is saved in the language cookie by a
 * Server Action, and the page then shows the new language
 * (MEMORY D-136, D-139, D-140).
 *
 * @returns The language switch.
 */
export function LanguageSwitch() {
  const currentLocale = useLocale();
  const translateLanguageSwitch = useTranslations("languageSwitch");
  const [isSavingLocale, startSavingLocale] = useTransition();
  const currentChoice = languageChoices[currentLocale];
  const currentShortCode = translateLanguageSwitch(currentChoice.shortCodeKey);

  /**
   * Save the language of the menu item that the user chose.
   *
   * @param chosenLocale - The value of the chosen item, as Base UI
   *   reports it.
   */
  function handleLocaleChange(chosenLocale: string) {
    // Choosing the current language, or a second choice while saving,
    // does nothing.
    if (chosenLocale === currentLocale || isSavingLocale) {
      return;
    }

    // If saving fails (for example no network), the old language simply
    // stays and the user can try again.
    startSavingLocale(async () => {
      try {
        await saveLocaleChoiceInCookie(chosenLocale);
      } catch {
        return;
      }
    });
  }

  // Trigger: a borderless ghost button with the button corners
  // (site-header v2.1 spec.md §2, TASKS T-439), flag, short code and a
  // chevron that turns while the menu is open. Below 768px only the flag
  // and the chevron show. While the choice is saved, a spinner takes the
  // place of the chevron. The aria-label "Language: EN" also contains the
  // visible short code, so speech input still works (WCAG 2.5.3).
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={translateLanguageSwitch("triggerLabel", {
          shortCode: currentShortCode,
        })}
        aria-busy={isSavingLocale || undefined}
        className={cn(
          buttonVariants({ variant: "ghost", size: "sm" }),
          "gap-1.5 px-2",
          // Saving: a 1px --border ring and --muted-foreground text
          // (site-header v2.1 spec.md §2); the trigger stays enabled and
          // keeps its focus (D-247).
          isSavingLocale && "border-border text-muted-foreground",
        )}
      >
        <currentChoice.FlagIcon />
        <span className="max-md:hidden">{currentShortCode}</span>
        {isSavingLocale ? (
          <LoaderCircle
            aria-hidden="true"
            className="size-4 animate-spin motion-reduce:animate-none"
          />
        ) : (
          <ChevronDownIcon
            aria-hidden="true"
            className={cn(
              "size-3.5 text-subtle-foreground transition-transform",
              "group-data-popup-open/button:rotate-180",
              "motion-reduce:transition-none",
            )}
          />
        )}
      </DropdownMenuTrigger>

      {/* Menu: one radio item per language with flag and full name in
          its own language; the check mark shows the current one. The
          menu closes after a choice. */}
      <DropdownMenuContent align="end">
        <DropdownMenuLabel>{translateLanguageSwitch("menuLabel")}</DropdownMenuLabel>
        <DropdownMenuRadioGroup
          aria-label={translateLanguageSwitch("menuLabel")}
          value={currentLocale}
          onValueChange={handleLocaleChange}
        >
          {supportedLocales.map((locale) => {
            const { FlagIcon, nameKey } = languageChoices[locale];
            return (
              <DropdownMenuRadioItem
                key={locale}
                value={locale}
                lang={locale}
                closeOnClick
              >
                <FlagIcon />
                {translateLanguageSwitch(nameKey)}
              </DropdownMenuRadioItem>
            );
          })}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
