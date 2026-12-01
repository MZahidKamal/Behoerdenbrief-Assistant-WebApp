/**
 * Request configuration for next-intl: decides the UI language of each
 * request and loads the matching message file (MEMORY D-136).
 */
import { cookies } from "next/headers";
import { hasLocale, type Messages } from "next-intl";
import { getRequestConfig } from "next-intl/server";

import {
  defaultLocale,
  localeCookieName,
  supportedLocales,
  type SupportedLocale,
} from "@/i18n/locale-settings";

// One loader per language. The cookie value is only used as a key of
// this fixed map, never to build a file path, because it comes from
// the browser and cannot be trusted.
const messageLoaders: Record<SupportedLocale, () => Promise<Messages>> = {
  en: async () => (await import("@/messages/en.json")).default,
  bn: async () => (await import("@/messages/bn.json")).default,
};

/**
 * Find the UI language for this request.
 *
 * @param requestedLocale - A language that server code asked for on
 *   purpose, or undefined.
 * @returns A supported language code.
 */
async function resolveRequestLocale(
  requestedLocale: string | undefined,
): Promise<SupportedLocale> {
  // Server code can ask for one language on purpose, for example
  // getTranslations({ locale: "bn" }) for the fixed Bengali sentences
  // of an explanation (MEMORY D-138).
  if (hasLocale(supportedLocales, requestedLocale)) {
    return requestedLocale;
  }

  // Otherwise the cookie decides. Only a supported language code is
  // accepted; anything else gives the default (MEMORY D-136, D-137).
  const cookieStore = await cookies();
  const cookieValue = cookieStore.get(localeCookieName)?.value;
  return hasLocale(supportedLocales, cookieValue) ? cookieValue : defaultLocale;
}

/** next-intl configuration for the current request: language and messages. */
export default getRequestConfig(async ({ locale: requestedLocale }) => {
  const locale = await resolveRequestLocale(requestedLocale);

  return {
    locale,
    messages: await messageLoaders[locale](),
  };
});
