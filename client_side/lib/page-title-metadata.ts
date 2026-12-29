/**
 * The document title of a page (WCAG 2.4.2, TASKS T-458). After a link,
 * Next.js reads the new title to a screen reader, so every page needs its
 * own one. A page without it shows the app name of the root layout.
 */
import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

/** The message groups whose `title` is the title of a page. */
export type PageTitleMessageGroup =
  | "adminAuditLog"
  | "adminAuthorities"
  | "adminBilling"
  | "adminKnowledgeSources"
  | "adminMcpTokens"
  | "adminUsers"
  | "completeProfile"
  | "dashboard"
  | "letterHistory"
  | "letterUpload"
  | "login"
  | "notFound"
  | "passwordReset"
  | "profile"
  | "registration"
  | "reminderSettings"
  | "subscription"
  | "verificationCode";

/**
 * Give the head data of a page: its title in the UI language of the
 * request.
 *
 * @param messageGroup - The message group of the page.
 * @returns The head data with the title.
 */
export async function getPageTitleMetadata(
  messageGroup: PageTitleMessageGroup,
): Promise<Metadata> {
  const translatePage = await getTranslations(messageGroup);
  return { title: translatePage("title") };
}
