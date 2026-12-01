/**
 * Tells TypeScript which UI languages and message keys exist, so that
 * a wrong message key fails in `tsc --noEmit` (RULES §5).
 */
import type { SupportedLocale } from "@/i18n/locale-settings";
import type englishMessages from "@/messages/en.json";

declare module "next-intl" {
  interface AppConfig {
    Locale: SupportedLocale;
    Messages: typeof englishMessages;
  }
}
