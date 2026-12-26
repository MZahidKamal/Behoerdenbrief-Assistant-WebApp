/**
 * E2E tests of the letter history `/letters` (T-240; SCREENS S-11; PRD H-01,
 * E-07): every status, the deadlines, the pages with the address, the empty
 * and the error state, polling, a second user, and accessibility. The API is
 * mocked.
 */
import type { Page } from "@playwright/test";

import type { LetterListItem } from "@/features/letters/letter-history";
import { getTodayInBerlin } from "@/lib/berlin-date";
import { formatIsoDateAsGermanDate } from "@/lib/german-date";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import { buildOwnAccountResponse } from "@/tests/e2e/support/mock-api";
import {
  mockLetterHistory,
  type MockLetterHistory,
} from "@/tests/e2e/support/mock-letter-history";
import {
  logInAsSecondUserInOtherTab,
  logOutInOtherTab,
} from "@/tests/e2e/support/other-tab";
import {
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import { buildLetterListItem } from "@/tests/support/letter-list-item";

const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
const texts = englishMessages.letterHistory;

/** Give the date in Berlin some days from now, as `YYYY-MM-DD`. */
function getDateInDays(dayCount: number): string {
  const [year, month, day] = getTodayInBerlin(new Date())
    .split("-")
    .map(Number);
  return new Date(Date.UTC(year, month - 1, day + dayCount))
    .toISOString()
    .slice(0, 10);
}

// One letter for each status and each kind of deadline and reply. The first
// one has a very long name of an authority.
const mixedLetters: LetterListItem[] = [
  buildLetterListItem(1),
  buildLetterListItem(2, { processing_status: "processing" }),
  buildLetterListItem(3, { processing_status: "failed" }),
  buildLetterListItem(4, {
    processing_status: "ready",
    authority: {
      id: "9a1b0000-0000-4000-8000-000000000001",
      display_name:
        "Bundesverwaltungsgerichtsbarkeitsangelegenheitenverwaltungsamt",
    },
    effective_deadline: getDateInDays(12),
    reply_needed: true,
  }),
  buildLetterListItem(5, {
    processing_status: "ready",
    effective_deadline: getDateInDays(0),
    reply_needed: true,
    latest_version_number: 2,
  }),
  buildLetterListItem(6, {
    processing_status: "ready",
    effective_deadline: getDateInDays(1),
    reply_needed: true,
    latest_version_number: 1,
    is_sent: true,
  }),
  buildLetterListItem(7, {
    processing_status: "ready",
    effective_deadline: getDateInDays(-3),
    reply_needed: false,
  }),
];

/** Build letters that the app has finished, so nothing polls. */
function buildReadyLetters(count: number): LetterListItem[] {
  return Array.from({ length: count }, (_, index) =>
    buildLetterListItem(index + 1, { processing_status: "ready" }),
  );
}

/** Open the history as the invented user. */
async function openHistory(
  page: Page,
  letters: LetterListItem[],
  {
    path = "/letters",
    width = 1024,
    locale = "en" as EndToEndLocale,
    isReadOnly = false,
  } = {},
): Promise<MockLetterHistory> {
  const letterHistory = await mockLetterHistory(page, letters);
  await setLocaleCookie(page, locale);
  await openLoggedInPageAtWidth(
    page,
    path,
    width,
    buildOwnAccountResponse({ is_read_only: isReadOnly }),
  );
  return letterHistory;
}

/** The texts of all badges of each card. */
async function readBadgeTexts(page: Page): Promise<string[][]> {
  return page
    .locator("main li:has(h3)")
    .evaluateAll((cards) =>
      cards.map((card) =>
        Array.from(card.querySelectorAll("[data-slot='badge']")).map(
          (badge) => badge.textContent ?? "",
        ),
      ),
    );
}

/** The title of the list, which takes the focus after a page change. */
function getListTitle(page: Page) {
  return page.getByRole("heading", { level: 2, name: texts.listTitle });
}

test("test_cards_show_every_status_deadline_and_reply", async ({ page }) => {
  await openHistory(page, mixedLetters);
  await expect(page.getByRole("heading", { level: 3 })).toHaveCount(7);

  const dates = [12, 0, 1, -3].map((dayCount) =>
    formatIsoDateAsGermanDate(getDateInDays(dayCount)),
  );
  expect(await readBadgeTexts(page)).toEqual([
    ["Waiting"],
    ["Processing"],
    ["Failed"],
    ["Ready", `12 days left · ${dates[0]}`, "reply needed"],
    ["Ready", `Today is the last day · ${dates[1]}`, "v2"],
    ["Ready", `Tomorrow is the last day · ${dates[2]}`, "v1", "sent"],
    ["Ready", `The deadline has passed · ${dates[3]}`],
  ]);
  await expect(page.getByRole("heading", { level: 3 }).nth(2)).toHaveText(
    texts.authorityUnknown,
  );

  // Every deadline is amber, also the one in the past.
  const deadlineColours = await page
    .locator("[data-variant='deadline']")
    .evaluateAll((badges) => [
      ...new Set(badges.map((badge) => getComputedStyle(badge).color)),
    ]);
  expect(deadlineColours).toHaveLength(1);
  // S-12 does not exist yet, so no card leads to it.
  await expect(page.locator("main li:has(h3) a")).toHaveCount(0);
});

test("test_pages_stay_in_the_address_for_back_and_reload", async ({ page }) => {
  const letterHistory = await openHistory(page, buildReadyLetters(41));
  await expect(page.getByText("Page 1 of 3")).toBeVisible();
  await expect(getListTitle(page)).not.toBeFocused();

  const nextButton = page.getByRole("button", { name: texts.nextPageButton });
  await nextButton.click();
  await expect(page.getByText("Page 2 of 3")).toBeVisible();
  await expect(page).toHaveURL("/letters?page=2");
  await expect(getListTitle(page)).toBeFocused();
  await expect(getListTitle(page)).toBeInViewport();
  await nextButton.click();
  await expect(page.getByText("Page 3 of 3")).toBeVisible();
  await expect(page.getByRole("heading", { level: 3 })).toHaveCount(1);

  await page.goBack();
  await expect(page.getByText("Page 2 of 3")).toBeVisible();
  await page.reload();
  await expect(page.getByText("Page 2 of 3")).toBeVisible();
  await expect(page).toHaveURL("/letters?page=2");
  // The reload asked only for the page of the address.
  expect(letterHistory.requestedPages.at(-1)).toBe(2);

  // Also after another page of the app.
  const navigation = page.getByRole("navigation", { name: "Main navigation" });
  await navigation.getByRole("link", { name: "Profile" }).click();
  await expect(page).toHaveURL("/profile");
  await page.goBack();
  await expect(page.getByText("Page 2 of 3")).toBeVisible();
});

test("test_wrong_and_too_large_page_numbers_lead_to_a_real_page", async ({
  page,
}) => {
  const letterHistory = await openHistory(page, buildReadyLetters(21), {
    path: "/letters?page=-4",
  });
  await expect(page.getByText("Page 1 of 2")).toBeVisible();
  expect(new Set(letterHistory.requestedPages)).toEqual(new Set([1]));

  await page.goto("/letters?page=77");
  await expect(page.getByText("Page 2 of 2")).toBeVisible();
  await expect(page).toHaveURL("/letters?page=2");
});

test("test_empty_list_leads_to_the_upload", async ({ page }) => {
  await openHistory(page, []);

  await expect(page.getByText(texts.emptyText)).toBeVisible();
  await page.getByRole("link", { name: texts.newLetterLink }).click();

  await expect(page).toHaveURL("/upload");
});

test("test_read_only_account_sees_the_list_and_the_upload_link", async ({
  page,
}) => {
  const letterHistory = await openHistory(page, buildReadyLetters(1), {
    isReadOnly: true,
  });
  await expect(page.getByRole("heading", { level: 3 })).toHaveCount(1);

  letterHistory.letters = [];
  await page.reload();
  await expect(
    page.getByRole("link", { name: texts.newLetterLink }),
  ).toBeVisible();
});

test("test_error_can_be_tried_again_with_the_keyboard", async ({ page }) => {
  const letterHistory = await mockLetterHistory(page, buildReadyLetters(2));
  letterHistory.failure = { status: 429, code: "rate_limited" };
  await openLoggedInPageAtWidth(page, "/letters", 1024);
  await expect(page.getByText(texts.loadErrorTitle)).toBeVisible();

  letterHistory.failure = null;
  await page.getByRole("button", { name: texts.retryButton }).press("Enter");

  await expect(page.getByRole("heading", { level: 3 })).toHaveCount(2);
  await expect(page.getByText(texts.loadErrorTitle)).toHaveCount(0);
  await expect(getListTitle(page)).toBeFocused();
});

test("test_poll_shows_new_status_and_keeps_the_focus", async ({ page }) => {
  const letters = buildReadyLetters(21);
  const letterHistory = await openHistory(page, [
    buildLetterListItem(1),
    ...letters.slice(1),
  ]);
  const nextButton = page.getByRole("button", { name: texts.nextPageButton });
  await nextButton.focus();
  await expect(page.getByText(texts.statusQueued)).toBeVisible();
  // Count every change that a screen reader would read out.
  await page.evaluate(() => {
    const announcements: string[] = [];
    Object.assign(window, { announcements });
    for (const region of document.querySelectorAll("main [role='status']")) {
      new MutationObserver(() => {
        announcements.push(region.textContent ?? "");
      }).observe(region, { childList: true, characterData: true, subtree: true });
    }
  });

  letterHistory.letters = [
    buildLetterListItem(1, { processing_status: "processing" }),
    ...letters.slice(1),
  ];
  await expect(page.getByText(texts.statusProcessing)).toBeVisible();
  letterHistory.letters = letters;
  await expect(page.getByText(texts.statusProcessing)).toHaveCount(0);

  await expect(nextButton).toBeFocused();
  expect(
    await page.evaluate(
      () => (window as unknown as { announcements: string[] }).announcements,
    ),
  ).toEqual([]);
});

for (const [name, endSession] of [
  ["logout", logOutInOtherTab],
  ["second_user", logInAsSecondUserInOtherTab],
] as const) {
  test(`test_${name}_removes_the_letters_of_the_first_user`, async ({ page }) => {
    const letterHistory = await openHistory(page, buildReadyLetters(1));
    await expect(page.getByText("V-2026-000001")).toBeVisible();

    letterHistory.letters = [
      buildLetterListItem(500, { processing_status: "ready" }),
    ];
    await endSession(page);

    await expect(page.getByText("V-2026-000001")).toHaveCount(0);
    if (name === "second_user") {
      await expect(page.getByText("V-2026-000500")).toBeVisible();
    } else {
      await expect(page).toHaveURL(/\/login/);
    }
    expect(await page.content()).not.toContain("V-2026-000001");
  });
}

for (const locale of ["en", "bn"] as const) {
  for (const theme of ["light", "dark"] as const) {
    test(`test_history_fits_and_has_no_axe_issue_in_${theme}_${locale}`, async ({
      page,
    }) => {
      await storeThemeChoiceBeforeEveryLoad(page, theme);
      await openHistory(
        page,
        [...mixedLetters, ...buildReadyLetters(30).slice(7)],
        { locale },
      );
      await expect(
        page.getByRole("heading", {
          name: messagesByLocale[locale].letterHistory.listTitle,
        }),
      ).toBeVisible();
      await expect(page.getByRole("heading", { level: 3 })).toHaveCount(20);

      expect(await findAxeViolations(page)).toEqual([]);
      for (const width of [320, 375, 768, 1024, 1440]) {
        await page.setViewportSize({ width, height: 900 });
        await expectNoHorizontalScroll(page);
        expect(
          await getCutElements(
            page,
            "main :is(li, li > *, h1, h2, h3, dl, dt, dd, button, p, " +
              "[data-slot='badge'])",
          ),
        ).toEqual([]);
      }
    });
  }
}
