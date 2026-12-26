/**
 * Component tests for the navigation of the user area (SCREENS §2.1, TASKS
 * T-458). The path of the open page and the account come from fakes; the
 * texts are the real messages. jsdom has no ResizeObserver, so a fake calls
 * its callback at once, as the browser does after `observe`.
 */
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { UserNavigation } from "@/features/users/components/UserNavigation";
import { isUserNavigationItemOpen } from "@/features/users/user-navigation";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeNavigation, fakeOwnAccountQuery } = vi.hoisted(() => ({
  fakeNavigation: { pathname: "/dashboard" },
  fakeOwnAccountQuery: {
    data: undefined as { role: "user" | "admin" } | undefined,
  },
}));

vi.mock("next/navigation", () => ({
  usePathname: () => fakeNavigation.pathname,
}));

vi.mock("@/features/users/hooks/useOwnAccount", () => ({
  useOwnAccount: () => fakeOwnAccountQuery,
}));

const disconnectObserver = vi.fn();

/** A ResizeObserver that reports the first size at once. */
class FakeResizeObserver {
  constructor(private readonly reportSize: () => void) {}

  observe(): void {
    this.reportSize();
  }

  unobserve(): void {}

  disconnect(): void {
    disconnectObserver();
  }
}

const heightVariableName = "--bottom-navigation-height";
const navigationTexts = englishMessages.userNavigation;

/**
 * Build the navigation with its messages.
 *
 * @param locale - The UI language.
 * @returns The element to render.
 */
function buildUserNavigation(locale: "en" | "bn" = "en") {
  const messages = locale === "bn" ? bengaliMessages : englishMessages;
  return (
    <NextIntlClientProvider locale={locale} messages={messages}>
      <UserNavigation />
    </NextIntlClientProvider>
  );
}

/**
 * Read the text, the target and the mark of every link.
 *
 * @returns One entry per link, in order.
 */
function readLinks() {
  return screen.queryAllByRole("link").map((link) => ({
    text: link.textContent,
    path: link.getAttribute("href"),
    mark: link.getAttribute("aria-current"),
  }));
}

/**
 * Give the texts of the links that are marked as the open page.
 *
 * @returns The texts.
 */
function readMarkedLinkTexts(): (string | null)[] {
  return readLinks()
    .filter(({ mark }) => mark === "page")
    .map(({ text }) => text);
}

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", FakeResizeObserver);
  fakeNavigation.pathname = "/dashboard";
  fakeOwnAccountQuery.data = { role: "user" };
});

afterEach(() => {
  vi.unstubAllGlobals();
  disconnectObserver.mockClear();
});

describe("UserNavigation", () => {
  it("test_render_user_navigation_shows_five_links_for_user", () => {
    // Act
    render(buildUserNavigation());

    // Assert
    expect(readLinks()).toEqual([
      { text: navigationTexts.homeLink, path: "/dashboard", mark: "page" },
      { text: navigationTexts.lettersLink, path: "/letters", mark: null },
      { text: navigationTexts.newLetterLink, path: "/upload", mark: null },
      {
        text: navigationTexts.subscriptionLink,
        path: "/subscription",
        mark: null,
      },
      { text: navigationTexts.profileLink, path: "/profile", mark: null },
    ]);
  });

  it("test_render_user_navigation_adds_admin_link_for_admin", () => {
    // Arrange
    fakeOwnAccountQuery.data = { role: "admin" };

    // Act
    render(buildUserNavigation());

    // Assert
    expect(readLinks()).toHaveLength(6);
    expect(readLinks().at(-1)).toEqual({
      text: navigationTexts.adminLink,
      path: "/admin/authorities",
      mark: null,
    });
  });

  it("test_render_user_navigation_has_no_admin_link_without_account", () => {
    // Arrange
    fakeOwnAccountQuery.data = undefined;

    // Act
    render(buildUserNavigation());

    // Assert
    expect(readLinks()).toHaveLength(5);
  });

  it("test_render_user_navigation_is_named_landmark_with_list", () => {
    // Act
    render(buildUserNavigation());

    // Assert
    const navigation = screen.queryByRole("navigation", {
      name: "Main navigation",
    });
    expect(navigation).not.toBeNull();
    expect(screen.queryAllByRole("list")).toHaveLength(1);
    expect(screen.queryAllByRole("listitem")).toHaveLength(5);
  });

  it("test_render_user_navigation_hides_icons_from_screen_readers", () => {
    // Act
    const { container } = render(buildUserNavigation());

    // Assert
    const icons = Array.from(container.querySelectorAll("a svg"));
    expect(icons.map((icon) => icon.getAttribute("aria-hidden"))).toEqual([
      "true",
      "true",
      "true",
      "true",
      "true",
    ]);
  });

  it("test_render_user_navigation_shows_bengali_texts", () => {
    // Arrange
    fakeOwnAccountQuery.data = { role: "admin" };

    // Act
    render(buildUserNavigation("bn"));

    // Assert
    expect(
      screen.queryByRole("navigation", { name: "প্রধান মেনু" }),
    ).not.toBeNull();
    expect(readLinks().map(({ text }) => text)).toEqual([
      "হোম",
      "চিঠিপত্র",
      "নতুন চিঠি",
      "সাবস্ক্রিপশন",
      "প্রোফাইল",
      "অ্যাডমিন",
    ]);
  });

  it.each([
    ["/subscription", navigationTexts.subscriptionLink],
    ["/subscription/invoices", navigationTexts.subscriptionLink],
    ["/profile", navigationTexts.profileLink],
    ["/upload", navigationTexts.newLetterLink],
    ["/letters", navigationTexts.lettersLink],
  ])("test_user_navigation_marks_one_item_on_%s", (pathname, markedText) => {
    // Arrange
    fakeNavigation.pathname = pathname;

    // Act
    render(buildUserNavigation());

    // Assert
    expect(readMarkedLinkTexts()).toEqual([markedText]);
  });

  it("test_user_navigation_open_item_is_marked_by_weight_too", () => {
    // Act
    render(buildUserNavigation());

    // Assert
    const [homeLink, lettersLink] = screen.queryAllByRole("link");
    expect(Array.from(homeLink.classList)).toContain("font-medium");
    expect(Array.from(lettersLink.classList)).toContain("font-normal");
  });

  it("test_user_navigation_marks_no_item_on_page_with_similar_path", () => {
    // Arrange: starts with "/profile", but is another page.
    fakeNavigation.pathname = "/profile-pictures";

    // Act
    render(buildUserNavigation());

    // Assert
    expect(readMarkedLinkTexts()).toEqual([]);
  });

  it("test_user_navigation_is_not_on_complete_profile", () => {
    // Arrange
    fakeNavigation.pathname = "/complete-profile";

    // Act
    const { container } = render(buildUserNavigation());

    // Assert
    expect(container.childElementCount).toBe(0);
  });

  it("test_user_navigation_stays_mounted_when_page_changes", () => {
    // Arrange
    const { rerender } = render(buildUserNavigation());
    const navigationBefore = screen.queryByRole("navigation");

    // Act
    fakeNavigation.pathname = "/profile";
    rerender(buildUserNavigation());

    // Assert
    expect(screen.queryByRole("navigation")).toBe(navigationBefore);
    expect(readMarkedLinkTexts()).toEqual([navigationTexts.profileLink]);
  });

  it("test_user_navigation_gives_its_height_to_the_page", () => {
    // Arrange
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(
      DOMRect.fromRect({ height: 57.4 }),
    );
    const rootStyle = document.documentElement.style;

    // Act
    const { unmount } = render(buildUserNavigation());
    const heightWhileShown = rootStyle.getPropertyValue(heightVariableName);
    unmount();

    // Assert: rounded up, and gone with the navigation.
    expect(heightWhileShown).toBe("58px");
    expect(rootStyle.getPropertyValue(heightVariableName)).toBe("");
    expect(disconnectObserver).toHaveBeenCalledTimes(1);
  });
});

describe("isUserNavigationItemOpen", () => {
  it.each([
    ["/letters", "/letters", true],
    ["/letters", "/letters/123", true],
    ["/letters", "/letters-archive", false],
    ["/letters", "/dashboard", false],
  ])(
    "test_item_%s_is_open_on_%s_returns_%s",
    (itemPath, pathname, expectedResult) => {
      // Act
      const isOpen = isUserNavigationItemOpen(itemPath, pathname);

      // Assert
      expect(isOpen).toBe(expectedResult);
    },
  );
});
