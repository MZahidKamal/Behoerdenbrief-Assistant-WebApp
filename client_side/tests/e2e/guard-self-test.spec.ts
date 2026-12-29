/**
 * Self-tests of the test support in tests/e2e/support/.
 * end-to-end-test.ts: a request to an invented service address that no
 * test mocked must fail the test. `test.fail()` expects the failure, so
 * this test passes only while the guard works.
 * animation-helpers.ts: axe and the contrast check must see the final
 * look, never a menu that still fades in (MEMORY K-104).
 * standstill-evidence.ts: a page that is frozen on purpose must leave the
 * evidence that a real standstill needs (MEMORY K-127).
 */
import type { Page } from "@playwright/test";

import { waitForAnimationsToEnd } from "@/tests/e2e/support/animation-helpers";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { measureTextContrasts } from "@/tests/e2e/support/contrast-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { openHydratedPage } from "@/tests/e2e/support/page-helpers";
import {
  recordStandstillEvidence,
  removeSecrets,
} from "@/tests/e2e/support/standstill-evidence";

test("test_guard_fails_test_when_request_to_invented_api_is_not_mocked", async ({
  page,
}) => {
  test.fail();
  await openHydratedPage(page, "/login");

  // Nothing mocks this request; the guard aborts and records it.
  await page.evaluate(async () => {
    await fetch("http://127.0.0.1:54398/api/v1/me").catch(() => undefined);
  });
});

/**
 * Open the language menu on /login with an even fade of three seconds in
 * place of 150 ms, so a check that does not wait sees a pale menu, also
 * when axe itself starts late on a busy computer.
 *
 * @param page - The Playwright page.
 * @returns The open menu.
 */
async function openLanguageMenuWithSlowFade(page: Page) {
  await openHydratedPage(page, "/login");
  await page.addStyleTag({
    content:
      '[data-slot="dropdown-menu-content"] { transition: opacity 3s linear !important; }',
  });
  await page.getByRole("button", { name: "Language: EN" }).click();
  const menu = page.getByRole("menu");
  await expect(menu).toBeVisible();
  return menu;
}

test("test_axe_check_waits_for_the_fade_in_of_a_menu", async ({ page }) => {
  await openLanguageMenuWithSlowFade(page);

  expect(await findAxeViolations(page)).toEqual([]);
});

test("test_contrast_check_waits_for_the_fade_in_of_a_menu", async ({
  page,
}) => {
  const menu = await openLanguageMenuWithSlowFade(page);
  // The check turns transitions off, which would end a transition at once.
  // So the menu fades with an animation here, which only waiting can end.
  await page.addStyleTag({
    content: `
      @keyframes test-fade-in { from { opacity: 0; } }
      [data-slot="dropdown-menu-content"] { animation: test-fade-in 1s; }
    `,
  });
  // The check starts by adding a style that turns transitions off. Keep how
  // visible the menu is at that moment. Next.js can add its own tags to the
  // head, so only this style counts.
  await menu.evaluate((menuElement) => {
    new MutationObserver((_changes, observer) => {
      const lastHeadElement = document.head.lastElementChild;
      if (lastHeadElement?.textContent?.includes("transition: none")) {
        observer.disconnect();
        menuElement.dataset.opacityAtStart =
          getComputedStyle(menuElement).opacity;
      }
    }).observe(document.head, { childList: true });
  });
  const opacityBefore = await menu.evaluate(
    (menuElement) => getComputedStyle(menuElement).opacity,
  );

  await measureTextContrasts(page);

  expect(Number(opacityBefore)).toBeLessThan(1);
  await expect(menu).toHaveAttribute("data-opacity-at-start", "1");
});

test("test_animation_wait_covers_a_motion_that_starts_later", async ({
  page,
}) => {
  await page.setContent(`
    <style>
      #menu { transition: opacity 200ms; }
      #menu[data-starting-style] { opacity: 0; }
    </style>
    <div id="menu" data-starting-style>Menu</div>
  `);
  // Base UI takes the attribute away some frames after the menu is there.
  await page.evaluate(() => {
    const menuElement = document.querySelector("#menu");
    setTimeout(() => menuElement?.removeAttribute("data-starting-style"), 300);
  });

  await waitForAnimationsToEnd(page.locator("html"));

  const opacity = await page
    .locator("#menu")
    .evaluate((menuElement) => getComputedStyle(menuElement).opacity);
  expect(opacity).toBe("1");
});

test("test_animation_wait_ignores_endless_and_cancelled_animations", async ({
  page,
}) => {
  await page.setContent(`
    <style>@keyframes turn { to { rotate: 360deg; } }</style>
    <div style="animation: turn 1s linear infinite">Spinner</div>
    <div id="cancelled">Cancelled</div>
  `);
  await page.evaluate(() => {
    const cancelledAnimation = document
      .querySelector("#cancelled")
      ?.animate({ opacity: [0, 1] }, 60_000);
    // The wait looks at the animation first, then it is cancelled.
    cancelledAnimation?.finished.catch(() => undefined);
    setTimeout(() => cancelledAnimation?.cancel(), 300);
  });

  await waitForAnimationsToEnd(page.locator("html"), 5_000);
});

test("test_animation_wait_names_a_motion_that_never_ends", async ({ page }) => {
  await page.setContent(`
    <style>@keyframes too-long { to { opacity: 0; } }</style>
    <div data-slot="slow-box" style="animation: too-long 600s">Box</div>
  `);

  await expect(
    waitForAnimationsToEnd(page.locator("html"), 300),
  ).rejects.toThrow('Still moving after 300 ms: too-long on div "slow-box"');
});

test("test_evidence_shows_the_endless_loop_of_a_frozen_page", async ({
  browser,
}) => {
  const context = await browser.newContext();
  const recorder = recordStandstillEvidence(context);
  const page = await context.newPage();
  await openHydratedPage(page, "/login");
  await page.evaluate(() => {
    document.addEventListener("click", function freezeThePage() {
      console.info("The page freezes now.");
      while (true) {
        // Nothing ends this loop.
      }
    });
  });

  // This click never ends; closing the context at the end stops it.
  const isFrozen = page.waitForEvent("console");
  const click = page.getByRole("heading", { level: 1 }).click();
  click.catch(() => undefined);
  await isFrozen;
  const evidence = await recorder.collect();
  await context.close();

  expect(evidence).toMatchObject({
    browserAnswers: true,
    pages: [
      {
        pageAnswers: false,
        callStack: {
          stack: [expect.stringContaining("freezeThePage")],
          pageState: { readyState: "complete" },
        },
      },
    ],
  });
  const lastEventTypes = evidence.pages[0]?.lastEvents.map(({ type }) => type);
  expect(lastEventTypes?.slice(-2)).toEqual(["mouseup", "click"]);
  const workingSeconds = evidence.processes
    ?.filter(({ type }) => type === "renderer")
    .map((process) => process.processorSecondsInHalfASecond ?? 0);
  expect(Math.max(...(workingSeconds ?? []))).toBeGreaterThan(0.1);
});

test("test_evidence_shows_a_request_that_never_ends", async ({ browser }) => {
  const context = await browser.newContext();
  const recorder = recordStandstillEvidence(context);
  const page = await context.newPage();
  await page.route("**/never-ends**", () => undefined);
  await openHydratedPage(page, "/login");
  const request = page.waitForRequest("**/never-ends**");
  await page.evaluate(() => {
    void fetch("/never-ends?token=invented-secret").catch(() => undefined);
  });
  await request;

  const evidence = await recorder.collect();
  await context.close();

  expect(evidence).toMatchObject({
    browserAnswers: true,
    pages: [{ pageAnswers: true, pageState: { readyState: "complete" } }],
  });
  const evidenceText = JSON.stringify(evidence);
  expect(evidenceText).toContain("/never-ends");
  expect(evidenceText).not.toContain("invented-secret");
});

test("test_evidence_removes_secrets_from_an_error_text", () => {
  const longCode = "a1".repeat(20);
  const errorText = `Refused http://127.0.0.1/a?code=12345 for rahima@example.test with ${longCode}`;

  expect(removeSecrets(errorText)).toBe(
    "Refused http://127.0.0.1/a?[removed] for [removed] with [removed]",
  );
});
