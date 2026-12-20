/**
 * Development server frame probe of the menu focus (MEMORY K-75): opening
 * a menu moves the focus to the checked item, and no painted frame shows
 * the first item highlighted. The record keeps every frame while a menu
 * is open and every moment an item got the highlight, so a highlight that
 * lasted less than one frame is found too. Run these checks by hand with
 * playwright.development.config.ts.
 */
import type { Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  openHydratedPage,
  setLocaleCookie,
} from "@/tests/e2e/support/page-helpers";

/** What the page records while a menu is open. */
type MenuFrameRecord = {
  frames: Array<{
    highlightedItemName: string | null;
    focusedItemName: string | null;
  }>;
  highlightedItemNames: string[];
};

// Two menus whose checked item is not the first one: the theme menu with
// the default choice System, and the language menu in the Bengali UI.
const menuCases = [
  {
    menuName: "theme",
    locale: "en",
    triggerName: "Theme: System",
    firstItemName: "Light",
    checkedItemName: "System",
  },
  {
    menuName: "language",
    locale: "bn",
    triggerName: "ভাষা: বাং",
    firstItemName: "English",
    checkedItemName: "বাংলা",
  },
] as const;

const openMethods = [
  { openMethodName: "enter", key: "Enter" },
  { openMethodName: "space", key: "Space" },
  { openMethodName: "arrowdown", key: "ArrowDown" },
  { openMethodName: "mouse", key: null },
] as const;

/**
 * Before every load, record in every animation frame which item is
 * highlighted and which item has the focus while a menu is open, and
 * record every item that gets the highlight, also for a moment shorter
 * than a frame (a mutation with no old value is an added attribute).
 */
async function recordMenuHighlightInEveryFrame(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const menuFrameRecord: MenuFrameRecord = {
      frames: [],
      highlightedItemNames: [],
    };
    Object.assign(window, { menuFrameRecord });
    const readItemName = (element: Element | null) =>
      element?.textContent?.trim() ?? null;

    new MutationObserver((mutationRecords) => {
      for (const mutationRecord of mutationRecords) {
        if (mutationRecord.type === "attributes") {
          const targetElement = mutationRecord.target as Element;
          if (
            mutationRecord.oldValue === null &&
            targetElement.getAttribute("role") === "menuitemradio"
          ) {
            menuFrameRecord.highlightedItemNames.push(
              readItemName(targetElement) ?? "",
            );
          }
        }
        for (const addedNode of Array.from(mutationRecord.addedNodes)) {
          if (addedNode instanceof Element) {
            for (const highlightedItem of Array.from(
              addedNode.querySelectorAll(
                '[role="menuitemradio"][data-highlighted]',
              ),
            )) {
              menuFrameRecord.highlightedItemNames.push(
                readItemName(highlightedItem) ?? "",
              );
            }
          }
        }
      }
    }).observe(document, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ["data-highlighted"],
      attributeOldValue: true,
    });

    const sampleFrame = () => {
      if (document.querySelector('[role="menu"]')) {
        const focusedElement = document.activeElement;
        menuFrameRecord.frames.push({
          highlightedItemName: readItemName(
            document.querySelector('[role="menuitemradio"][data-highlighted]'),
          ),
          focusedItemName:
            focusedElement?.getAttribute("role") === "menuitemradio"
              ? readItemName(focusedElement)
              : null,
        });
      }
      requestAnimationFrame(sampleFrame);
    };
    requestAnimationFrame(sampleFrame);
  });
}

/** Wait thirty animation frames, so the open menu has settled. */
async function waitForThirtyFrames(page: Page): Promise<void> {
  await page.evaluate(
    () =>
      new Promise<void>((resolve) => {
        let frameCount = 0;
        const countFrame = () => {
          frameCount += 1;
          if (frameCount >= 30) {
            resolve();
          } else {
            requestAnimationFrame(countFrame);
          }
        };
        requestAnimationFrame(countFrame);
      }),
  );
}

for (const menuCase of menuCases) {
  for (const { openMethodName, key } of openMethods) {
    test(`test_${menuCase.menuName}_${openMethodName}_open_never_paints_the_first_item_lit`, async ({
      page,
    }) => {
      // Arrange
      await setLocaleCookie(page, menuCase.locale);
      await recordMenuHighlightInEveryFrame(page);
      await openHydratedPage(page, "/login");
      const trigger = page.getByRole("button", { name: menuCase.triggerName });

      // Act
      if (key === null) {
        await trigger.click();
      } else {
        await trigger.focus();
        await page.keyboard.press(key);
      }
      await expect(page.getByRole("menu")).toBeVisible();
      await waitForThirtyFrames(page);

      // Assert, on painted frames only (the frames the user can see): the
      // first recorded frame already shows the checked item highlighted,
      // and no frame shows the first item highlighted or focused. On a key
      // open, Base UI's queued first step gives the first item the
      // highlight for a moment inside one update, before paint; that
      // DOM-only highlight is counted in the output, not checked.
      const menuFrameRecord = await page.evaluate(
        () =>
          (window as unknown as { menuFrameRecord: MenuFrameRecord })
            .menuFrameRecord,
      );
      expect(menuFrameRecord.frames.length).toBeGreaterThan(0);
      expect(menuFrameRecord.frames[0]?.highlightedItemName).toBe(
        menuCase.checkedItemName,
      );
      expect(
        menuFrameRecord.frames.filter(
          (frame) =>
            frame.highlightedItemName === menuCase.firstItemName ||
            frame.focusedItemName === menuCase.firstItemName,
        ),
      ).toEqual([]);
      const domOnlyFirstItemHighlightCount =
        menuFrameRecord.highlightedItemNames.filter(
          (itemName) => itemName === menuCase.firstItemName,
        ).length;
      console.log(
        `${menuCase.menuName} ${openMethodName}: ` +
          `${menuFrameRecord.frames.length} painted frames checked, ` +
          `DOM-only first-item highlights: ${domOnlyFirstItemHighlightCount}`,
      );
      await expect(
        page.getByRole("menuitemradio", { name: menuCase.checkedItemName }),
      ).toBeFocused();
    });
  }
}
