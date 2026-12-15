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

// Each fake font gives only the CSS variable class that the layout uses.
vi.mock("next/font/google", () => ({
  Noto_Sans: () => ({ variable: "noto-sans-variable" }),
  Noto_Sans_Bengali: () => ({ variable: "noto-sans-bengali-variable" }),
}));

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

  it("test_render_root_layout_shows_header_before_main_when_rendered", async () => {
    // Act
    const renderedDocument = await renderRootLayoutToDocument();

    // Assert
    const bodyChildNames = Array.from(renderedDocument.body.children).map(
      (childElement) => childElement.tagName,
    );
    expect(bodyChildNames).toEqual(["HEADER", "MAIN"]);
  });

  it("test_render_root_layout_adds_english_language_and_font_variables_when_locale_is_en", async () => {
    // Act
    const renderedDocument = await renderRootLayoutToDocument();

    // Assert
    const htmlElement = renderedDocument.documentElement;
    expect(htmlElement.lang).toBe("en");
    expect(htmlElement.classList).toContain("noto-sans-variable");
    expect(htmlElement.classList).toContain("noto-sans-bengali-variable");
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

    // Assert
    const appNameElement = renderedDocument.querySelector("header p");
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
