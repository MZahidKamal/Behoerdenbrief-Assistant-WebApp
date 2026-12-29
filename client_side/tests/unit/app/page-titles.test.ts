/**
 * Unit tests for the document titles of the pages (WCAG 2.4.2, TASKS
 * T-458). generateMetadata uses next-intl/server, which only works inside
 * the Next.js build, so the tests use a fake with real translations. The
 * not-found page has its own test file.
 */
import { describe, expect, it, vi } from "vitest";

import { generateMetadata as generateLoginMetadata } from "@/app/(auth)/login/page";
import { generateMetadata as generateRegisterMetadata } from "@/app/(auth)/register/page";
import { generateMetadata as generateResetPasswordMetadata } from "@/app/(auth)/reset-password/page";
import { generateMetadata as generateVerifyCodeMetadata } from "@/app/(auth)/verify-code/page";
import { generateMetadata as generateCompleteProfileMetadata } from "@/app/(user)/complete-profile/page";
import { generateMetadata as generateDashboardMetadata } from "@/app/(user)/dashboard/page";
import { generateMetadata as generateLettersMetadata } from "@/app/(user)/letters/page";
import { generateMetadata as generateReminderSettingsMetadata } from "@/app/(user)/notifications/page";
import { generateMetadata as generateProfileMetadata } from "@/app/(user)/profile/page";
import { generateMetadata as generateSubscriptionMetadata } from "@/app/(user)/subscription/page";
import { generateMetadata as generateUploadMetadata } from "@/app/(user)/upload/page";
import { generateMetadata as generateAuditLogMetadata } from "@/app/admin/audit-log/page";
import { generateMetadata as generateAuthoritiesMetadata } from "@/app/admin/authorities/page";
import { generateMetadata as generateBillingMetadata } from "@/app/admin/billing/page";
import { generateMetadata as generateMcpTokensMetadata } from "@/app/admin/mcp-tokens/page";
import { generateMetadata as generateSourcesMetadata } from "@/app/admin/sources/page";
import { generateMetadata as generateUsersMetadata } from "@/app/admin/users/page";
import type { SupportedLocale } from "@/i18n/locale-settings";
import type { PageTitleMessageGroup } from "@/lib/page-title-metadata";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

// The UI language of the fake request. vi.hoisted makes it exist before
// the vi.mock factory runs.
const fakeRequest = vi.hoisted(() => ({ locale: "en" as SupportedLocale }));

// getTranslations uses the real translator with the message file of the
// test's language.
vi.mock("next-intl/server", async () => {
  const { createTranslator } = await import("next-intl");
  const messagesByLocale = {
    en: (await import("@/messages/en.json")).default,
    bn: (await import("@/messages/bn.json")).default,
  };
  return {
    getTranslations: async (namespace: PageTitleMessageGroup) =>
      createTranslator({
        locale: fakeRequest.locale,
        messages: messagesByLocale[fakeRequest.locale],
        namespace,
      }),
  };
});

describe("generateMetadata of the pages", () => {
  it.each([
    ["login", generateLoginMetadata],
    ["registration", generateRegisterMetadata],
    ["passwordReset", generateResetPasswordMetadata],
    ["verificationCode", generateVerifyCodeMetadata],
    ["completeProfile", generateCompleteProfileMetadata],
    ["dashboard", generateDashboardMetadata],
    ["profile", generateProfileMetadata],
    ["subscription", generateSubscriptionMetadata],
    ["letterHistory", generateLettersMetadata],
    ["letterUpload", generateUploadMetadata],
    ["adminAuthorities", generateAuthoritiesMetadata],
    ["adminKnowledgeSources", generateSourcesMetadata],
    ["adminUsers", generateUsersMetadata],
    ["adminBilling", generateBillingMetadata],
    ["adminMcpTokens", generateMcpTokensMetadata],
    ["adminAuditLog", generateAuditLogMetadata],
    ["reminderSettings", generateReminderSettingsMetadata],
  ] as const)(
    "test_generate_metadata_returns_title_of_%s_in_both_languages",
    async (messageGroup, generateMetadata) => {
      // Act
      fakeRequest.locale = "en";
      const englishMetadata = await generateMetadata();
      fakeRequest.locale = "bn";
      const bengaliMetadata = await generateMetadata();

      // Assert
      expect(englishMetadata.title).toBe(englishMessages[messageGroup].title);
      expect(bengaliMetadata.title).toBe(bengaliMessages[messageGroup].title);
    },
  );
});
