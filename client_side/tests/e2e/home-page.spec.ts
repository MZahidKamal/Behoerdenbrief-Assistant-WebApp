/**
 * E2E tests of the page /dashboard (S-09 v2.2 spec.md §2, §3; TASKS
 * T-445): the title on the aurora field and the link cards to the profile
 * and the reminders.
 */
import { measureTextContrasts } from "@/tests/e2e/support/contrast-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
} from "@/tests/e2e/support/layout-helpers";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import {
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

// The page title in each UI language (messages: dashboard.title).
const pageTitles: Record<EndToEndLocale, string> = { en: "Home", bn: "হোম" };

// The link cards; the usage card beside them has its own spec
// (subscription-page.spec.ts).
const linkCardSelector = "main a.link-card";

for (const locale of ["en", "bn"] as const) {
  test(`test_home_title_lies_on_the_aurora_field_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openLoggedInPageAtWidth(page, "/dashboard", 1440);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(
      pageTitles[locale],
    );

    // aurora-field.spec.ts checks the contrast of every text in this list.
    const pageTexts = (await measureTextContrasts(page))
      .filter(({ isOnPageBackground }) => isOnPageBackground)
      .map(({ text }) => text.trim());
    expect(pageTexts).toContain(pageTitles[locale]);
  });
}

test("test_home_link_cards_lead_to_profile_and_reminders", async ({ page }) => {
  await openLoggedInPageAtWidth(page, "/dashboard", 320);

  const linkCards = page.locator(linkCardSelector);
  await expect(linkCards).toHaveCount(2);
  for (const [index, { name, path }] of [
    { name: "Profile", path: "/profile" },
    { name: "Reminders", path: "/notifications" },
  ].entries()) {
    await expect(linkCards.nth(index)).toHaveAccessibleName(name);
    await expect(linkCards.nth(index)).toHaveAttribute("href", path);
    // The whole card is the link, at least 88px high (design.html).
    const linkBox = await getBox(page, `${linkCardSelector}[href="${path}"]`);
    expect(linkBox.height).toBeGreaterThanOrEqual(88);
  }
  await expectNoHorizontalScroll(page);
});

for (const { motion, arrowTranslate } of [
  { motion: "no-preference", arrowTranslate: "3px" },
  { motion: "reduce", arrowTranslate: "none" },
] as const) {
  test(`test_home_link_arrow_on_hover_with_motion_${motion}`, async ({
    page,
  }) => {
    await page.emulateMedia({ reducedMotion: motion });
    await openLoggedInPageAtWidth(page, "/dashboard", 1440);
    const linkCard = page.locator(linkCardSelector).first();
    const arrow = linkCard.locator(".link-card-arrow");
    await expect(arrow).toHaveCSS("translate", "none");

    await linkCard.hover();

    await expect(arrow).toHaveCSS("translate", arrowTranslate);
  });
}
