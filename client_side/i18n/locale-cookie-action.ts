"use server";

/**
 * Server Action that saves the UI language chosen in the language
 * switch in the cookie NEXT_LOCALE (MEMORY D-136, D-139).
 */
import { cookies } from "next/headers";
import { hasLocale } from "next-intl";

import {
  localeCookieMaxAgeInSeconds,
  localeCookieName,
  supportedLocales,
} from "@/i18n/locale-settings";

/**
 * Save the chosen UI language in the language cookie. After the cookie
 * is set, Next.js renders the current page again, so the new language
 * shows at once.
 *
 * @param requestedLocale - The language code sent by the browser, for
 *   example "bn". Any value that is not a supported language is ignored.
 * @returns Nothing.
 */
export async function saveLocaleChoiceInCookie(
  requestedLocale: unknown,
): Promise<void> {
  // A Server Action is a public endpoint: anyone can call it with any
  // value. Only "en" or "bn" is saved; anything else sets no cookie.
  if (!hasLocale(supportedLocales, requestedLocale)) {
    return;
  }

  // Only the server reads the cookie (HttpOnly). Lax still sends it when
  // the app is opened from a link on another site. Secure only in
  // production, so local development over http keeps working.
  const cookieStore = await cookies();
  cookieStore.set(localeCookieName, requestedLocale, {
    path: "/",
    maxAge: localeCookieMaxAgeInSeconds,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    httpOnly: true,
  });
}
