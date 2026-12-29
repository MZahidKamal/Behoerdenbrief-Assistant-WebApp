/**
 * E2E tests of the document titles (WCAG 2.4.2, TASKS T-458): every built
 * page has its own title in the UI language, and the title changes with the
 * page, so a screen reader announces the new page after a link.
 */
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { builtPages, openBuiltPage } from "@/tests/e2e/support/built-pages";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { setLocaleCookie } from "@/tests/e2e/support/page-helpers";

/**
 * Give the expected title of each page path. The start page is empty until
 * TASKS T-459 and keeps the app name.
 *
 * @param messages - The messages of the UI language.
 * @returns The titles by path.
 */
function getTitlesByPath(
  messages: typeof englishMessages,
): Record<string, string> {
  return {
    "/": messages.layout.appName,
    "/login": messages.login.title,
    "/register": messages.registration.title,
    "/verify-code": messages.verificationCode.title,
    "/reset-password": messages.passwordReset.title,
    "/page-that-does-not-exist": messages.notFound.title,
    "/complete-profile": messages.completeProfile.title,
    "/dashboard": messages.dashboard.title,
    "/profile": messages.profile.title,
    "/subscription": messages.subscription.title,
    "/notifications": messages.reminderSettings.title,
    "/letters": messages.letterHistory.title,
    "/upload": messages.letterUpload.title,
    "/admin/authorities": messages.adminAuthorities.title,
    "/admin/sources": messages.adminKnowledgeSources.title,
    "/admin/users": messages.adminUsers.title,
    "/admin/billing": messages.adminBilling.title,
    "/admin/mcp-tokens": messages.adminMcpTokens.title,
    "/admin/audit-log": messages.adminAuditLog.title,
  };
}

const localeCases = [
  { locale: "en", messages: englishMessages },
  { locale: "bn", messages: bengaliMessages },
] as const;

for (const { locale, messages } of localeCases) {
  const titlesByPath = getTitlesByPath(messages);

  for (const builtPage of builtPages) {
    test(`test_${builtPage.name}_page_has_its_own_title_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await builtPage.prepare?.(page);

      await openBuiltPage(page, builtPage);

      await expect(page).toHaveTitle(titlesByPath[builtPage.path]);
    });
  }

  test(`test_title_changes_with_link_of_admin_navigation_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    const sourcesPage = builtPages.find(({ name }) => name === "admin_sources");
    await sourcesPage?.prepare?.(page);
    await page.goto("/admin/authorities");
    const adminNavigation = page.getByRole("navigation", {
      name: messages.adminNavigation.navigationLabel,
    });
    await expect(page).toHaveTitle(titlesByPath["/admin/authorities"]);

    await adminNavigation
      .getByRole("link", { name: messages.adminNavigation.knowledgeSourcesLink })
      .click();
    await expect(page).toHaveTitle(titlesByPath["/admin/sources"]);

    await adminNavigation
      .getByRole("link", { name: messages.adminNavigation.authoritiesLink })
      .click();
    await expect(page).toHaveTitle(titlesByPath["/admin/authorities"]);
  });
}

test("test_every_built_page_path_has_a_different_title", () => {
  for (const { messages } of localeCases) {
    const titles = Object.values(getTitlesByPath(messages));
    expect(new Set(titles).size).toBe(titles.length);
  }
});
