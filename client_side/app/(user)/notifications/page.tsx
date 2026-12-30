/**
 * Reminder settings page `/notifications` (SCREENS S-14): the reminders by
 * email and push message, the days before a deadline, and the devices with
 * push messages. A basic page (SCREENS §2.4).
 */
import type { Metadata } from "next";
import { useTranslations } from "next-intl";

import { UserPage, UserPageTitle } from "@/components/ui/UserPage";
import { PushDevicesCard } from "@/features/notifications/components/PushDevicesCard";
import { ReminderSettingsCard } from "@/features/notifications/components/ReminderSettingsCard";
import { getPageTitleMetadata } from "@/lib/page-title-metadata";

// The guard in app/(user)/layout.tsx shows this page only after the
// browser knows the account, so a navigation here cannot be instant
// (MEMORY D-237).
export const instant = false;

/**
 * Page title of the reminder settings page, in the UI language of the
 * request.
 *
 * @returns The head data of the page.
 */
export function generateMetadata(): Promise<Metadata> {
  return getPageTitleMetadata("reminderSettings");
}

/**
 * The reminder settings page of a logged-in user.
 *
 * @returns The page content.
 */
export default function ReminderSettingsPage() {
  const translateReminders = useTranslations("reminderSettings");
  return (
    <UserPage>
      <UserPageTitle
        id="reminder-settings-title"
        title={translateReminders("title")}
      />
      <ReminderSettingsCard />
      <PushDevicesCard />
    </UserPage>
  );
}
