import type { Metadata } from "next";
import { Noto_Sans, Noto_Sans_Bengali } from "next/font/google";

import { SiteHeader } from "@/components/ui/SiteHeader";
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

/** Page title and other head data that Next.js adds to every page. */
export const metadata: Metadata = {
  title: "Behördenbrief Assistant",
};

/**
 * Root layout that wraps every page of the app: the header on top and
 * the page content in the main area below it.
 *
 * @param props - Layout props from Next.js.
 * @param props.children - The page content to render inside the body.
 * @returns The HTML document with the page content.
 */
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${notoSans.variable} ${notoSansBengali.variable} h-full antialiased`}
    >
      <body className="flex min-h-full flex-col">
        <SiteHeader />
        <main
          id="main-content"
          className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 md:px-6 lg:px-8 lg:py-8"
        >
          {children}
        </main>
      </body>
    </html>
  );
}
