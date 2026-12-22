/**
 * Component tests for the root layout.
 * The layout returns the <html> element, which cannot be rendered inside a
 * test container, so it is rendered to an HTML string instead.
 * next/font and next-intl/server only work inside the Next.js build, so
 * the tests use fakes. The fakes give the UI language of each test and
 * real translations from the message files.
 */
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import RootLayout, { generateMetadata } from "@/app/layout";
import type { SupportedLocale } from "@/i18n/locale-settings";

// The UI language of the fake request. vi.hoisted makes it exist before
// the vi.mock factories run.
const fakeRequest = vi.hoisted(() => ({ locale: "en" as SupportedLocale }));

// A spy in place of the real ServiceWorkerRegistration. It renders
// nothing, like the real one, and shows whether the layout uses it.
const serviceWorkerRegistrationSpy = vi.hoisted(() => vi.fn(() => null));

vi.mock("@/lib/ServiceWorkerRegistration", () => ({
  ServiceWorkerRegistration: serviceWorkerRegistrationSpy,
}));

// A spy in place of the real ExpiredSessionHandler, which needs the App
// Router. It renders nothing, like the real one (MEMORY D-234).
const expiredSessionHandlerSpy = vi.hoisted(() => vi.fn(() => null));

vi.mock("@/lib/ExpiredSessionHandler", () => ({
  ExpiredSessionHandler: expiredSessionHandlerSpy,
}));

// cacheLife works only inside the Next.js build. The spy shows how long
// the year of the server HTML is kept (lib/server-year.ts).
const cacheLifeSpy = vi.hoisted(() => vi.fn());

vi.mock("next/cache", () => ({ cacheLife: cacheLifeSpy }));

// The calls of the fake font loaders, as loader name and options. The
// layout calls each loader once, when its module loads, before any test
// runs; a plain list keeps the calls, whatever happens to mock state.
const fontLoaderCalls = vi.hoisted(
  () => [] as { loaderName: string; options: object }[],
);

// Fake font loaders. Each gives only the CSS variable class that the
// layout uses, and records the options the layout passed.
vi.mock("next/font/google", () => {
  const buildFakeFontLoader =
    (loaderName: string, variable: string) => (options: object) => {
      fontLoaderCalls.push({ loaderName, options });
      return { variable };
    };
  return {
    Geist: buildFakeFontLoader("Geist", "geist-variable"),
    Geist_Mono: buildFakeFontLoader("Geist_Mono", "geist-mono-variable"),
    Instrument_Serif: buildFakeFontLoader(
      "Instrument_Serif",
      "instrument-serif-variable",
    ),
    Noto_Sans_Bengali: buildFakeFontLoader(
      "Noto_Sans_Bengali",
      "noto-sans-bengali-variable",
    ),
    Tiro_Bangla: buildFakeFontLoader("Tiro_Bangla", "tiro-bangla-variable"),
  };
});

// getLocale gives the test's language. getTranslations uses the real
// translator with the message file of that language.
vi.mock("next-intl/server", async () => {
  const { createTranslator } = await import("next-intl");
  const messagesByLocale = {
    en: (await import("@/messages/en.json")).default,
    bn: (await import("@/messages/bn.json")).default,
  };
  return {
    getLocale: async () => fakeRequest.locale,
    getTranslations: async (namespace: "layout") =>
      createTranslator({
        locale: fakeRequest.locale,
        messages: messagesByLocale[fakeRequest.locale],
        namespace,
      }),
  };
});

// On the server, NextIntlClientProvider reads the language and the
// messages from i18n/request.ts. The test version gets them as props.
vi.mock("next-intl", async (importOriginal) => {
  const actualNextIntl = await importOriginal<typeof import("next-intl")>();
  const messagesByLocale = {
    en: (await import("@/messages/en.json")).default,
    bn: (await import("@/messages/bn.json")).default,
  };
  return {
    ...actualNextIntl,
    NextIntlClientProvider: ({ children }: { children: ReactNode }) => (
      <actualNextIntl.NextIntlClientProvider
        locale={fakeRequest.locale}
        messages={messagesByLocale[fakeRequest.locale]}
      >
        {children}
      </actualNextIntl.NextIntlClientProvider>
    ),
  };
});

/**
 * Render the root layout around a child and parse it into a document.
 *
 * @returns The parsed document.
 */
async function renderRootLayoutToDocument(): Promise<Document> {
  const rootLayoutElement = await RootLayout({
    params: Promise.resolve({}),
    children: <p>Child content</p>,
  });
  const htmlMarkup = renderToStaticMarkup(rootLayoutElement);
  return new DOMParser().parseFromString(htmlMarkup, "text/html");
}

describe("RootLayout", () => {
  beforeEach(() => {
    fakeRequest.locale = "en";
    serviceWorkerRegistrationSpy.mockClear();
    expiredSessionHandlerSpy.mockClear();
  });

  it("test_render_root_layout_puts_children_inside_main_when_rendered", async () => {
    // Act
    const renderedDocument = await renderRootLayoutToDocument();

    // Assert
    const mainElements = renderedDocument.querySelectorAll("main");
    expect(mainElements).toHaveLength(1);
    expect(mainElements[0].id).toBe("main-content");
    expect(mainElements[0].innerHTML).toBe("<p>Child content</p>");
  });

  it("test_render_root_layout_ends_with_footer_and_current_berlin_year", async () => {
    // Arrange: 00:00 on 1 January in Berlin, still 31 December in UTC.
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-31T23:00:00Z") });

    // Act
    const renderedDocument = await renderRootLayoutToDocument();
    vi.useRealTimers();

    // Assert: the server already writes the right year (TASKS T-454).
    const lastBodyChild = renderedDocument.body.lastElementChild;
    expect(lastBodyChild?.tagName).toBe("FOOTER");
    expect(lastBodyChild?.textContent).toContain("© 2027 ");
    // Kept for about an hour, not for the 30 days of "max".
    expect(cacheLifeSpy).toHaveBeenLastCalledWith("hours");
  });

  it("test_render_root_layout_shows_header_before_main_when_rendered", async () => {
    // Act
    const renderedDocument = await renderRootLayoutToDocument();

    // Assert
    const bodyChildNames = Array.from(renderedDocument.body.children).map(
      (childElement) => childElement.tagName,
    );
    // The decorative aurora field comes first (TASKS T-451); the decorative
    // header hairline sits between header and main (site-header v2.1,
    // TASKS T-439).
    expect(bodyChildNames).toEqual(["DIV", "HEADER", "DIV", "MAIN", "FOOTER"]);
    const auroraElement = renderedDocument.body.children[0];
    expect(auroraElement.getAttribute("data-slot")).toBe("aurora-field");
    expect(auroraElement.getAttribute("aria-hidden")).toBe("true");
    expect(auroraElement.childNodes).toHaveLength(0);
    const hairlineElement = renderedDocument.body.children[2];
    expect(hairlineElement.getAttribute("data-slot")).toBe(
      "site-header-hairline",
    );
    expect(hairlineElement.getAttribute("aria-hidden")).toBe("true");
  });

  it("test_render_root_layout_adds_english_language_and_font_variables_when_locale_is_en", async () => {
    // Act
    const renderedDocument = await renderRootLayoutToDocument();

    // Assert
    const htmlElement = renderedDocument.documentElement;
    expect(htmlElement.lang).toBe("en");
    // The five v2.1 fonts and nothing else, so no Noto Sans (Latin).
    expect(Array.from(htmlElement.classList)).toEqual([
      "geist-variable",
      "geist-mono-variable",
      "instrument-serif-variable",
      "noto-sans-bengali-variable",
      "tiro-bangla-variable",
      "h-full",
      "antialiased",
    ]);
  });

  it("test_render_root_layout_sets_bengali_language_when_locale_is_bn", async () => {
    // Arrange
    fakeRequest.locale = "bn";

    // Act
    const renderedDocument = await renderRootLayoutToDocument();

    // Assert
    expect(renderedDocument.documentElement.lang).toBe("bn");
  });

  it("test_render_root_layout_shows_translated_app_name_in_header_when_rendered", async () => {
    // Act
    const renderedDocument = await renderRootLayoutToDocument();

    // Assert: the name screen readers read (site-header v2.1 spec.md §2,
    // a visually hidden copy; the visible copy is aria-hidden).
    const appNameElement = renderedDocument.querySelector("header p > .sr-only");
    expect(appNameElement?.textContent).toBe("Behördenbrief Assistant");
  });

  it("test_render_root_layout_renders_service_worker_registration_once_when_rendered", async () => {
    // Act
    await renderRootLayoutToDocument();

    // Assert
    expect(serviceWorkerRegistrationSpy).toHaveBeenCalledOnce();
  });

  it("test_render_root_layout_renders_expired_session_handler_once", async () => {
    // Act
    await renderRootLayoutToDocument();

    // Assert
    expect(expiredSessionHandlerSpy).toHaveBeenCalledOnce();
  });
});

describe("generateMetadata", () => {
  it("test_generate_metadata_returns_app_name_as_title_when_called", async () => {
    // Act
    const metadata = await generateMetadata();

    // Assert
    expect(metadata.title).toBe("Behördenbrief Assistant");
  });
});

// The options of each font of Design System v2.1 (spec.md §5.3; MEMORY
// D-294, D-298): only the weights, styles and subsets the app uses.
const expectedFontOptions: {
  loaderName: string;
  options: object;
}[] = [
  {
    loaderName: "Geist",
    options: {
      subsets: ["latin", "latin-ext"],
      weight: ["300", "400", "500", "600"],
      display: "swap",
      variable: "--font-geist",
    },
  },
  {
    loaderName: "Geist_Mono",
    options: {
      subsets: ["latin", "latin-ext"],
      weight: ["400", "500"],
      display: "swap",
      preload: false,
      variable: "--font-geist-mono",
    },
  },
  {
    loaderName: "Instrument_Serif",
    options: {
      subsets: ["latin", "latin-ext"],
      weight: "400",
      style: ["normal", "italic"],
      display: "swap",
      variable: "--font-instrument-serif",
    },
  },
  {
    loaderName: "Noto_Sans_Bengali",
    options: {
      subsets: ["bengali"],
      weight: ["300", "400", "500"],
      display: "swap",
      variable: "--font-noto-sans-bengali",
    },
  },
  {
    loaderName: "Tiro_Bangla",
    options: {
      subsets: ["bengali"],
      weight: "400",
      style: "italic",
      display: "swap",
      preload: false,
      variable: "--font-tiro-bangla",
    },
  },
];

describe("font loaders", () => {
  for (const { loaderName, options } of expectedFontOptions) {
    it(`test_root_layout_loads_${loaderName}_with_v2_1_options`, () => {
      // Act
      const optionsOfLoader = fontLoaderCalls
        .filter((fontLoaderCall) => fontLoaderCall.loaderName === loaderName)
        .map((fontLoaderCall) => fontLoaderCall.options);

      // Assert: one call with exactly these options.
      expect(optionsOfLoader).toEqual([options]);
    });
  }
});
