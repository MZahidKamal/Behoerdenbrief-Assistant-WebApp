import type { Metadata } from "next";
import { Noto_Sans, Noto_Sans_Bengali } from "next/font/google";
import { NextIntlClientProvider } from "next-intl";
import { getLocale, getTranslations } from "next-intl/server";

import { SiteHeader } from "@/components/ui/SiteHeader";
import { AuthSessionProvider } from "@/lib/AuthSessionProvider";
import { ExpiredSessionHandler } from "@/lib/ExpiredSessionHandler";
import { QueryProvider } from "@/lib/QueryProvider";
import { ServiceWorkerRegistration } from "@/lib/ServiceWorkerRegistration";
import "./globals.css";

// Noto Sans covers Latin text with German umlauts and ß. Only the
// subsets and weights we use are loaded (UI_DESIGN §4, §16).
const notoSans = Noto_Sans({
  subsets: ["latin", "latin-ext"],
  weight: ["400", "500", "600"],
  display: "swap",
  variable: "--font-noto-sans",
});

// Noto Sans Bengali covers Bengali text (UI_DESIGN §4, §16).
const notoSansBengali = Noto_Sans_Bengali({
  subsets: ["bengali"],
  weight: ["400", "500", "600"],
  display: "swap",
  variable: "--font-noto-sans-bengali",
});

/**
 * Lets the root layout wait for the request. The UI language comes from
 * a cookie and sets <html lang>, so the app has no static shell
 * (MEMORY D-136).
 */
export const instant = false;

/**
 * Page title and other head data that Next.js adds to every page.
 * The title comes from the message file of the current UI language.
 *
 * @returns The head data for every page.
 */
export async function generateMetadata(): Promise<Metadata> {
  const translateLayout = await getTranslations("layout");
  return { title: translateLayout("appName") };
}

/**
 * Root layout that wraps every page of the app: the header on top and
 * the page content in the main area below it, in the UI language of
 * the request.
 *
 * @param props - Layout props from Next.js.
 * @param props.children - The page content to render inside the body.
 * @returns The HTML document with the page content.
 */
export default async function RootLayout({ children }: LayoutProps<"/">) {
  // The UI language comes from the cookie (i18n/request.ts). <html lang>
  // tells the browser and screen readers which language the page uses.
  const locale = await getLocale();

  // NextIntlClientProvider gives the language and the messages to Client
  // Components. It reads both from i18n/request.ts, so it needs no props.
  // QueryProvider gives the TanStack Query client to the header and the
  // pages, so their hooks can load API data (MEMORY D-141).
  // AuthSessionProvider gives the login state and the access token to the
  // header and the pages; it sits inside QueryProvider, because it empties
  // the query cache on logout and when the user changes (MEMORY D-146).
  // ExpiredSessionHandler ends the session on an API 401 and leads to the
  // login page when the session ends; it shows nothing (MEMORY D-234).
  // ServiceWorkerRegistration registers the push service worker on every
  // page; it needs no provider and shows nothing (MEMORY D-149).
  return (
    <html
      lang={locale}
      className={`${notoSans.variable} ${notoSansBengali.variable} h-full antialiased`}
    >
      <body className="flex min-h-full flex-col">
        <ServiceWorkerRegistration />
        <NextIntlClientProvider>
          <QueryProvider>
            <AuthSessionProvider>
              <ExpiredSessionHandler />
              <SiteHeader />
              <main
                id="main-content"
                className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 md:px-6 lg:px-8 lg:py-8"
              >
                {children}
              </main>
            </AuthSessionProvider>
          </QueryProvider>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
