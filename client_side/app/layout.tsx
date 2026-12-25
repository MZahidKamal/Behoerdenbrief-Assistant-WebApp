import type { Metadata, Viewport } from "next";
import {
  Geist,
  Geist_Mono,
  Instrument_Serif,
  Noto_Sans_Bengali,
  Tiro_Bangla,
} from "next/font/google";
import { NextIntlClientProvider } from "next-intl";
import { getLocale, getTranslations } from "next-intl/server";

import { SiteFooter } from "@/components/ui/SiteFooter";
import { SiteHeader } from "@/components/ui/SiteHeader";
import { AuthSessionProvider } from "@/lib/AuthSessionProvider";
import { ExpiredSessionHandler } from "@/lib/ExpiredSessionHandler";
import { QueryProvider } from "@/lib/QueryProvider";
import { getServerYearInBerlin } from "@/lib/server-year";
import { ServiceWorkerRegistration } from "@/lib/ServiceWorkerRegistration";
import { ThemePreferenceProvider } from "@/lib/ThemePreferenceProvider";
import "./globals.css";

// The fonts of Design System v2.1 (spec.md §5.3). next/font downloads
// them at build time and serves them from our own domain (UI_DESIGN §16).
// Only the subsets, weights and styles we use are loaded.

// Geist is the Latin text font; latin-ext covers German umlauts and ß.
const geist = Geist({
  subsets: ["latin", "latin-ext"],
  weight: ["300", "400", "500", "600"],
  display: "swap",
  variable: "--font-geist",
});

// Geist Mono shows numbers, codes, dates and reference numbers. Few
// texts use it, so the browser does not preload it.
const geistMono = Geist_Mono({
  subsets: ["latin", "latin-ext"],
  weight: ["400", "500"],
  display: "swap",
  preload: false,
  variable: "--font-geist-mono",
});

// Instrument Serif is the font of the English titles, with an italic
// accent word.
const instrumentSerif = Instrument_Serif({
  subsets: ["latin", "latin-ext"],
  weight: "400",
  style: ["normal", "italic"],
  display: "swap",
  variable: "--font-instrument-serif",
});

// Noto Sans Bengali covers all Bengali text, the titles included.
const notoSansBengali = Noto_Sans_Bengali({
  subsets: ["bengali"],
  weight: ["300", "400", "500"],
  display: "swap",
  variable: "--font-noto-sans-bengali",
});

// Tiro Bangla Italic is only for the accent word of a Bengali title. Few
// texts use it, so the browser does not preload it.
const tiroBangla = Tiro_Bangla({
  subsets: ["bengali"],
  weight: "400",
  style: "italic",
  display: "swap",
  preload: false,
  variable: "--font-tiro-bangla",
});

// The CSS variable class of every font; app/globals.css reads the
// variables in its font stacks.
const fontVariableClassNames = [
  geist,
  geistMono,
  instrumentSerif,
  notoSansBengali,
  tiroBangla,
]
  .map((font) => font.variable)
  .join(" ");

/**
 * Lets the root layout wait for the request. The UI language comes from
 * a cookie and sets <html lang>, so the app has no static shell
 * (MEMORY D-136).
 */
export const instant = false;

/**
 * The page reaches to the edges of a phone screen. Only then does the
 * browser give the safe areas that the bottom bar of the user area needs
 * (TASKS T-458); app/globals.css keeps them free on every page.
 */
export const viewport: Viewport = { viewportFit: "cover" };

/**
 * Page title and other head data that Next.js adds to every page. The
 * title is the app name; each page with an own title replaces it
 * (lib/page-title-metadata.ts).
 *
 * @returns The head data for every page.
 */
export async function generateMetadata(): Promise<Metadata> {
  const translateLayout = await getTranslations("layout");
  return { title: translateLayout("appName") };
}

/**
 * Root layout that wraps every page of the app: the header on top, the
 * page content in the main area below it and the footer at the end, in the
 * UI language of the request.
 *
 * @param props - Layout props from Next.js.
 * @param props.children - The page content to render inside the body.
 * @returns The HTML document with the page content.
 */
export default async function RootLayout({ children }: LayoutProps<"/">) {
  // The UI language comes from the cookie (i18n/request.ts). <html lang>
  // tells the browser and screen readers which language the page uses.
  const locale = await getLocale();

  // The year of the footer in the server HTML; in the browser the footer
  // follows the browser clock (TASKS T-454).
  const serverYear = await getServerYearInBerlin();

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
  // ThemePreferenceProvider gives the theme choice to the header and loads
  // public/theme-preference.js, which sets the theme class on <html> before
  // the first paint (TASKS T-437). The script changes the class and the
  // style of <html> before hydration, so <html> has suppressHydrationWarning;
  // it covers only the attributes of <html>, not its children.
  return (
    <html
      lang={locale}
      className={`${fontVariableClassNames} h-full antialiased`}
      suppressHydrationWarning
    >
      <body className="relative flex min-h-full flex-col">
        {/* The aurora field behind every page, decoration only; the body is
            "relative", so the field never gets longer than the page. */}
        <div
          aria-hidden="true"
          data-slot="aurora-field"
          className="aurora-field"
        />
        <ThemePreferenceProvider>
          <ServiceWorkerRegistration />
          <NextIntlClientProvider>
            <QueryProvider>
              <AuthSessionProvider>
                <ExpiredSessionHandler />
                <SiteHeader />
                <main
                  id="main-content"
                  className="mx-auto w-full max-w-[1180px] flex-1 px-4 py-6 md:px-6 lg:px-10 lg:py-8"
                >
                  {children}
                </main>
                <SiteFooter serverYear={serverYear} />
              </AuthSessionProvider>
            </QueryProvider>
          </NextIntlClientProvider>
        </ThemePreferenceProvider>
      </body>
    </html>
  );
}
