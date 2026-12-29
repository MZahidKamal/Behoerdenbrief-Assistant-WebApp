/**
 * E2E tests of the MCP access tokens page (T-299; SCREENS S-23; PRD AD-14;
 * MEMORY D-354): the secret, which is only in the open dialog; the lost
 * answer; one request for several clicks; the revoke; the keyboard, axe and
 * small widths. Supabase Auth and the API are mocked.
 */
import type { Page } from "@playwright/test";

import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { prepareAdminListPage } from "@/tests/e2e/support/built-pages";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import { mockMcpAccessTokens } from "@/tests/e2e/support/mock-mcp-access-tokens";
import {
  logInAsSecondUserInOtherTab,
  logOutInOtherTab,
} from "@/tests/e2e/support/other-tab";
import {
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import {
  buildMcpAccessToken,
  inventedFullToken,
} from "@/tests/support/admin-lists";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

const tokensPagePath = "/admin/mcp-tokens";
const partnerName = "Invented partner";

const longWord = "x".repeat(100);
const crowdedTokens = [
  buildMcpAccessToken(1, {
    partner_name: longWord,
    expires_at: "2027-12-31T23:00:00Z",
    last_used_at: "2026-12-28T10:00:00Z",
  }),
  buildMcpAccessToken(2, {
    is_valid: false,
    expires_at: "2026-12-01T11:30:00Z",
  }),
  buildMcpAccessToken(3, {
    is_valid: false,
    revoked_at: "2026-12-28T10:00:00Z",
  }),
];

/**
 * Read every place of the browser that could keep the secret, without the
 * page itself. The two caches are those of TanStack Query; React knows the
 * client from the props of its provider.
 */
async function readHiddenPlaces(page: Page): Promise<string> {
  return page.evaluate(() => {
    type FiberNode = {
      return: FiberNode | null;
      memoizedProps: { client?: QueryClientLike } | null;
    };
    type CacheLike = { getAll: () => Array<{ state: unknown }> };
    type QueryClientLike = {
      getQueryCache?: () => CacheLike;
      getMutationCache?: () => CacheLike;
    };

    // Go up from the page title to the provider of the query client.
    const title = document.querySelector("h1") as unknown as Record<
      string,
      FiberNode
    >;
    const fiberKey = Object.keys(title).find((key) =>
      key.startsWith("__reactFiber$"),
    );
    let node: FiberNode | null = fiberKey === undefined ? null : title[fiberKey];
    while (node !== null && node.memoizedProps?.client?.getQueryCache === undefined) {
      node = node.return;
    }
    const queryClient = node?.memoizedProps?.client;
    if (queryClient === undefined) {
      throw new Error("The query client was not found.");
    }
    const mutationStates = queryClient
      .getMutationCache?.()
      .getAll()
      .map(({ state }) => state);
    const queryStates = queryClient
      .getQueryCache?.()
      .getAll()
      .map(({ state }) => state);
    return JSON.stringify({
      mutationStates,
      queryStates,
      address: window.location.href,
      historyState: window.history.state,
      title: document.title,
      localStorage: { ...window.localStorage },
      sessionStorage: { ...window.sessionStorage },
      cookies: document.cookie,
    });
  });
}

/** Read the whole page with the values of its fields. */
async function readPage(page: Page): Promise<string> {
  return page.evaluate(() =>
    JSON.stringify([
      document.documentElement.outerHTML,
      [...document.querySelectorAll("input, textarea")].map(
        (field) => (field as HTMLInputElement).value,
      ),
    ]),
  );
}

/** Replace the clipboard of the browser before the page loads. */
async function setClipboard(page: Page, behaviour: "works" | "refuses") {
  await page.addInitScript((isRefused) => {
    Object.defineProperty(navigator, "clipboard", {
      value: {
        writeText: async (text: string) => {
          if (isRefused) {
            throw new DOMException("Refused", "NotAllowedError");
          }
          (window as unknown as { copiedText: string }).copiedText = text;
        },
      },
    });
  }, behaviour === "refuses");
}

for (const locale of endToEndLocales) {
  const messages = messagesByLocale[locale];
  const texts = messages.adminMcpTokens;
  const listTexts = messages.adminLists;

  /** Give a button by its name. */
  const getButton = (page: Page, name: string) =>
    page.getByRole("button", { name, exact: true });

  /** Give the dialog with the new token. */
  const getTokenDialog = (page: Page) =>
    page.getByRole("dialog", { name: texts.tokenDialogTitle });

  /** Give the button that revokes a token. */
  const getRevokeButton = (page: Page, name: string, prefix: string) =>
    getButton(
      page,
      texts.revokeButtonLabel.replace("{name}", name).replace("{prefix}", prefix),
    );

  /** Open the page as an admin with these tokens. */
  async function openTokensPage(page: Page, tokens = [buildMcpAccessToken(1)]) {
    await setLocaleCookie(page, locale);
    await prepareAdminListPage(page);
    const tokenMock = await mockMcpAccessTokens(page, tokens);
    await openHydratedPage(page, tokensPagePath);
    await expect(
      page.getByRole("heading", { level: 2, name: tokens[0].partner_name }),
    ).toBeVisible();
    return tokenMock;
  }

  /** Create a token and wait for its dialog. */
  async function createToken(page: Page) {
    await page.getByLabel(texts.partnerLabel, { exact: true }).fill(partnerName);
    await getButton(page, texts.createButton).click();
    await expect(getTokenDialog(page)).toBeVisible();
  }

  test(`test_new_token_is_only_in_the_open_dialog_in_${locale}`, async ({
    page,
  }) => {
    const consoleTexts: string[] = [];
    page.on("console", (message) => consoleTexts.push(message.text()));
    const sentTexts: string[] = [];
    page.on("request", (request) =>
      sentTexts.push(request.url(), request.postData() ?? ""),
    );
    await openTokensPage(page);
    const historyLength = await page.evaluate(() => window.history.length);
    await createToken(page);

    // The open dialog has it once, and no other place has it.
    const dialog = getTokenDialog(page);
    await expect(dialog.getByRole("textbox")).toHaveValue(inventedFullToken);
    await expect(getButton(page, texts.copyButton)).toBeFocused();
    expect(await readHiddenPlaces(page)).not.toContain(inventedFullToken);

    // Before the check mark: Escape, a click beside it, and "Close".
    await page.keyboard.press("Escape");
    await page.mouse.click(5, 5);
    await dialog
      .getByRole("button", { name: texts.closeButton })
      .click({ force: true });
    await page.waitForTimeout(300);
    await expect(dialog).toBeVisible();

    await dialog.getByRole("checkbox").click();
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(getButton(page, texts.createButton)).toBeFocused();
    await expect(
      page.getByText(texts.createdText.replace("{name}", partnerName)),
    ).toBeVisible();

    // After closing it is nowhere, and nothing sent or logged it.
    expect(await readHiddenPlaces(page)).not.toContain(inventedFullToken);
    expect(await readPage(page)).not.toContain(inventedFullToken);
    expect(consoleTexts.join("\n")).not.toContain(inventedFullToken);
    expect(sentTexts.join("\n")).not.toContain(inventedFullToken);
    expect(await page.evaluate(() => window.history.length)).toBe(historyLength);
    expect(await page.title()).toBe(texts.title);
  });

  test(`test_new_token_is_gone_after_leaving_the_page_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await prepareAdminListPage(page);
    await mockMcpAccessTokens(page, [buildMcpAccessToken(1)]);
    await openHydratedPage(page, "/admin/authorities");
    await page
      .getByRole("link", { name: messages.adminNavigation.mcpTokensLink, exact: true })
      .click();
    await createToken(page);

    // Next.js keeps a left page hidden; the token may not stay in it.
    await page.goBack();
    await expect(page).toHaveURL(/\/admin\/authorities$/);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect.poll(() => readPage(page)).not.toContain(inventedFullToken);
    expect(await readHiddenPlaces(page)).not.toContain(inventedFullToken);

    await page.goForward();
    await expect(getButton(page, texts.createButton)).toBeVisible();
    await expect(getTokenDialog(page)).toHaveCount(0);
    expect(await readPage(page)).not.toContain(inventedFullToken);
  });

  test(`test_new_token_is_gone_after_a_logout_in_${locale}`, async ({ page }) => {
    await openTokensPage(page);
    await createToken(page);
    await logOutInOtherTab(page);
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await readPage(page)).not.toContain(inventedFullToken);
    expect(await readHiddenPlaces(page)).not.toContain(inventedFullToken);
  });

  test(`test_new_token_is_gone_after_another_login_in_${locale}`, async ({
    page,
  }) => {
    await openTokensPage(page);
    await createToken(page);
    await logInAsSecondUserInOtherTab(page);
    await expect.poll(() => readPage(page)).not.toContain(inventedFullToken);
    await expect(getTokenDialog(page)).toHaveCount(0);
  });

  test(`test_copy_button_copies_the_token_in_${locale}`, async ({ page }) => {
    await setClipboard(page, "works");
    await openTokensPage(page);
    await createToken(page);
    const dialog = getTokenDialog(page);
    await getButton(page, texts.copyButton).click();
    await expect(dialog.getByRole("status")).toHaveText(texts.copiedText);
    expect(
      await page.evaluate(
        () => (window as unknown as { copiedText: string }).copiedText,
      ),
    ).toBe(inventedFullToken);
  });

  test(`test_refused_copy_selects_the_token_in_${locale}`, async ({ page }) => {
    await setClipboard(page, "refuses");
    await openTokensPage(page);
    await createToken(page);
    const dialog = getTokenDialog(page);
    await getButton(page, texts.copyButton).click();
    await expect(dialog.getByRole("alert")).toHaveText(texts.copyRefusedText);
    await expect(dialog.getByRole("textbox")).toBeFocused();
    expect(
      await dialog.getByRole("textbox").evaluate((field) => {
        const input = field as HTMLInputElement;
        return input.value.slice(input.selectionStart ?? 0, input.selectionEnd ?? 0);
      }),
    ).toBe(inventedFullToken);
  });

  test(`test_lost_answer_says_so_and_shows_the_unseen_token_in_${locale}`, async ({
    page,
  }) => {
    const tokenMock = await openTokensPage(page);
    tokenMock.loseNextAnswer();
    await page.getByLabel(texts.partnerLabel, { exact: true }).fill(partnerName);
    await getButton(page, texts.createButton).click();
    const alert = page.getByRole("alert").filter({ hasText: texts.lostAnswerTitle });
    await expect(alert).toContainText(texts.lostAnswerText);
    await expect(
      page.getByRole("heading", { level: 2, name: partnerName, exact: true }),
    ).toBeVisible();

    // Nothing is sent again by itself, also not when the admin comes back.
    await page.context().setOffline(true);
    await page.context().setOffline(false);
    await page.waitForTimeout(1500);
    expect(tokenMock.getCreateRequests()).toHaveLength(1);
    expect(tokenMock.countListRequests()).toBe(2);
  });

  test(`test_several_clicks_create_one_token_in_${locale}`, async ({ page }) => {
    const tokenMock = await openTokensPage(page);
    await page.getByLabel(texts.partnerLabel, { exact: true }).fill(partnerName);
    // All in one moment, before the page can draw itself again.
    await getButton(page, texts.createButton).evaluate((button) => {
      for (let clickCount = 0; clickCount < 5; clickCount += 1) {
        (button as HTMLButtonElement).click();
      }
    });
    await expect(getTokenDialog(page)).toBeVisible();
    await page.waitForTimeout(300);
    expect(tokenMock.getCreateRequests()).toEqual([
      { partner_name: partnerName, expires_at: null },
    ]);
  });

  test(`test_revoke_works_and_says_when_it_was_done_before_in_${locale}`, async ({
    page,
  }) => {
    const tokenMock = await openTokensPage(page, [
      buildMcpAccessToken(1),
      buildMcpAccessToken(2, { is_valid: false }),
    ]);

    // An expired token can be revoked too.
    await getRevokeButton(page, "Invented partner 2", "prefix-2").click();
    const question = page.getByRole("alertdialog");
    await expect(question).toContainText("Invented partner 2");
    await expect(question).toContainText("prefix-2");
    await question
      .getByRole("button", { name: texts.revokeConfirmButton })
      .click();
    await expect(
      page.getByText(texts.revokedText.replace("{name}", "Invented partner 2")),
    ).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
    await expect(
      getRevokeButton(page, "Invented partner 2", "prefix-2"),
    ).toHaveCount(0);

    // Another admin is faster: 409.
    tokenMock.revokeAllElsewhere();
    await getRevokeButton(page, "Invented partner 1", "prefix-1").click();
    await question
      .getByRole("button", { name: texts.revokeConfirmButton })
      .click();
    await expect(
      page.getByText(
        texts.alreadyRevokedText.replace("{name}", "Invented partner 1"),
      ),
    ).toBeVisible();
    await expect(question).toHaveCount(0);
    await expect(page.getByText(texts.statusRevoked, { exact: true })).toHaveCount(2);
  });

  test(`test_page_works_with_the_keyboard_only_in_${locale}`, async ({ page }) => {
    await setClipboard(page, "works");
    await openTokensPage(page);

    // A refused form, then both fields and Enter.
    const partnerField = page.getByLabel(texts.partnerLabel, { exact: true });
    await partnerField.focus();
    await page.keyboard.press("Enter");
    const summary = page
      .getByRole("alert")
      .filter({ hasText: listTexts.errorSummaryTitle });
    await expect(summary).toBeFocused();
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    await expect(partnerField).toBeFocused();
    await page.keyboard.type(partnerName);
    await page.keyboard.press("Tab");
    await page.keyboard.type("31.12.2100");
    await page.keyboard.press("Enter");

    // The dialog: copy, the check mark, close.
    const dialog = getTokenDialog(page);
    await expect(getButton(page, texts.copyButton)).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(dialog.getByRole("status")).toHaveText(texts.copiedText);
    await page.keyboard.press("Tab");
    await expect(dialog.getByRole("checkbox")).toBeFocused();
    await page.keyboard.press("Space");
    await page.keyboard.press("Tab");
    await expect(dialog.getByRole("button", { name: texts.closeButton })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(dialog).toHaveCount(0);
    await expect(getButton(page, texts.createButton)).toBeFocused();
    await expect(page.locator("main")).toContainText(
      texts.expiryDayText.replace("{date}", "31.12.2100"),
    );

    // The question before a revoke starts on "Cancel".
    const revokeButton = getRevokeButton(page, "Invented partner 1", "prefix-1");
    await revokeButton.focus();
    await page.keyboard.press("Enter");
    await expect(getButton(page, texts.cancelButton)).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(revokeButton).toBeFocused();
  });

  for (const themeChoice of ["light", "dark"] as const) {
    test(`test_mcp_tokens_have_no_axe_violations_in_${themeChoice}_in_${locale}`, async ({
      page,
    }) => {
      await storeThemeChoiceBeforeEveryLoad(page, themeChoice);
      await setClipboard(page, "refuses");
      await openTokensPage(page, crowdedTokens);
      expect(await findAxeViolations(page)).toEqual([]);
      await getButton(page, texts.createButton).click();
      await expect(page.getByRole("alert").getByRole("link")).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);
      await createToken(page);
      await getButton(page, texts.copyButton).click();
      await expect(getTokenDialog(page).getByRole("alert")).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);
    });
  }

  // 1280px at 200 % zoom leaves 640 CSS pixels (DESIGN_HANDOFF §5).
  for (const width of [320, 640, 1024]) {
    test(`test_mcp_tokens_have_no_sideways_scroll_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await prepareAdminListPage(page);
      await mockMcpAccessTokens(page, crowdedTokens);
      await openPageAtWidth(page, tokensPagePath, width);
      await expect(
        page.getByRole("heading", { level: 2, name: longWord }),
      ).toBeVisible();
      await page
        .getByLabel(texts.lastDayLabel, { exact: true })
        .fill("31.02.2027");
      await getButton(page, texts.createButton).click();
      await expect(page.getByRole("alert").getByRole("link").first()).toBeVisible();
      await expectNoHorizontalScroll(page);
      expect(await getCutElements(page, "[data-slot='card']")).toEqual([]);

      await page.getByLabel(texts.lastDayLabel, { exact: true }).fill("");
      await page.getByLabel(texts.partnerLabel, { exact: true }).fill(longWord);
      await getButton(page, texts.createButton).click();
      await expect(getTokenDialog(page)).toBeVisible();
      await expectNoHorizontalScroll(page);
      expect(await getCutElements(page, "[data-slot='modal-dialog']")).toEqual([]);

      // The question before a revoke has the long name too.
      await getTokenDialog(page).getByRole("checkbox").click();
      await getTokenDialog(page)
        .getByRole("button", { name: texts.closeButton })
        .click();
      await getRevokeButton(page, longWord, "prefix-1").click();
      await expect(page.getByRole("alertdialog")).toBeVisible();
      expect(await getCutElements(page, "[data-slot='modal-dialog']")).toEqual([]);
    });
  }
}

test.describe("in a browser with another time zone", () => {
  test.use({ timezoneId: "America/New_York" });

  test("test_last_day_ends_at_midnight_in_berlin", async ({ page }) => {
    await prepareAdminListPage(page);
    const tokenMock = await mockMcpAccessTokens(page, []);
    await openHydratedPage(page, tokensPagePath);
    const texts = englishMessages.adminMcpTokens;
    await page.getByLabel(texts.partnerLabel, { exact: true }).fill(partnerName);
    await page.getByLabel(texts.lastDayLabel, { exact: true }).fill("28.03.2027");
    await page.getByRole("button", { name: texts.createButton }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    expect(tokenMock.getCreateRequests()).toEqual([
      { partner_name: partnerName, expires_at: "2027-03-28T22:00:00Z" },
    ]);
    await expect(page.locator("main")).toContainText("End of 28.03.2027");
  });
});
