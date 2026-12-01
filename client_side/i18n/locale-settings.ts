/**
 * Language settings for the UI: the supported languages, the default
 * language and the cookie that keeps the user's choice
 * (MEMORY D-136, D-137).
 */

/** The UI languages: English and Bengali (PRD §4, MEMORY D-004). */
export const supportedLocales = ["en", "bn"] as const;

/** One supported UI language code, for example "bn". */
export type SupportedLocale = (typeof supportedLocales)[number];

/** The UI language when there is no valid cookie (MEMORY D-137). */
export const defaultLocale: SupportedLocale = "en";

/** Name of the cookie that keeps the chosen UI language (MEMORY D-136). */
export const localeCookieName = "NEXT_LOCALE";

/**
 * How long the browser keeps the language cookie: one year, in seconds
 * (MEMORY D-139).
 */
export const localeCookieMaxAgeInSeconds = 60 * 60 * 24 * 365;
