/**
 * Hook with the state of the reminder settings form (SCREENS S-14).
 *
 * It keeps only what the user changed. Every other field shows the stored
 * value, also when a newer one arrives while the page is open.
 */
import { useRef, useState } from "react";

import {
  useChangeNotificationSettings,
  type NotificationSettingsChangeRequest,
} from "@/features/notifications/hooks/useChangeNotificationSettings";
import {
  commonReminderDays,
  formatOtherDays,
  hasSameDays,
  joinReminderDays,
  readOtherDays,
  type CommonReminderDay,
} from "@/features/notifications/reminder-days";
import type { OwnAccount } from "@/features/users/login-redirect";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";
import { useErrorSummaryFocus } from "@/lib/useErrorSummaryFocus";
import { useFormCloseStatus } from "@/lib/useFormCloseStatus";

/** What the user changed since the last save; a missing field is unchanged. */
type ReminderSettingsDraft = {
  isEmailEnabled?: boolean;
  isPushEnabled?: boolean;
  checkedDays: Partial<Record<CommonReminderDay, boolean>>;
  otherDaysText?: string;
};

/** Why the days cannot be saved. */
export type ReminderDaysError = "wrongOtherDays" | "noDay";

const emptyDraft: ReminderSettingsDraft = { checkedDays: {} };

/**
 * Give the state of the form.
 *
 * @param storedSettings - The settings of the account in the cache.
 * @returns The shown values `isEmailEnabled`, `isPushEnabled`,
 *   `isDayChecked` and `otherDaysText`; `daysError` and
 *   `isErrorSummaryShown` with its `errorSummaryRef`; `saveResult`,
 *   `saveError` and `isSaving`; and the functions `changeEmail`,
 *   `changePush`, `changeDay`, `changeOtherDays`, `checkOtherDays` (after the
 *   field lost the focus) and `save`.
 */
export function useReminderSettingsForm(
  storedSettings: OwnAccount["notification_settings"],
) {
  const changeMutation = useChangeNotificationSettings();
  const [draft, setDraft] = useState(emptyDraft);
  const [isOtherDaysChecked, setIsOtherDaysChecked] = useState(false);
  const [isSaveRefused, setIsSaveRefused] = useState(false);
  const { errorSummaryRef, focusErrorSummary } = useErrorSummaryFocus();
  const { closeResult, showCloseResult, clearCloseResult } =
    useFormCloseStatus<"saved" | "unchanged">();
  // Stops a second click before the next render.
  const isSavingRef = useRef(false);

  const storedDays = storedSettings.reminder_days_before_deadline;
  const isEmailEnabled =
    draft.isEmailEnabled ?? storedSettings.reminder_email_enabled;
  const isPushEnabled =
    draft.isPushEnabled ?? storedSettings.reminder_push_enabled;
  const otherDaysText = draft.otherDaysText ?? formatOtherDays(storedDays);

  /** Tell if the checkbox of a day is set. */
  function isDayChecked(day: CommonReminderDay): boolean {
    return draft.checkedDays[day] ?? storedDays.includes(day);
  }

  const otherDays = readOtherDays(otherDaysText);
  const chosenDays =
    otherDays === null
      ? null
      : joinReminderDays(commonReminderDays.filter(isDayChecked), otherDays);

  /** Give the error of the days, or null. */
  function getDaysError(): ReminderDaysError | null {
    if (chosenDays === null) {
      return isOtherDaysChecked || isSaveRefused ? "wrongOtherDays" : null;
    }
    return chosenDays.length === 0 && isSaveRefused ? "noDay" : null;
  }
  const daysError = getDaysError();

  /** Change the draft; a running save must not lose a later change. */
  function changeDraft(changes: Partial<ReminderSettingsDraft>) {
    if (isSavingRef.current) {
      return;
    }
    clearCloseResult();
    setDraft((currentDraft) => ({ ...currentDraft, ...changes }));
  }

  /** Give only the changed fields. */
  function getChanges(newDays: number[]): NotificationSettingsChangeRequest {
    const changes: NotificationSettingsChangeRequest = {};
    if (isEmailEnabled !== storedSettings.reminder_email_enabled) {
      changes.reminder_email_enabled = isEmailEnabled;
    }
    if (isPushEnabled !== storedSettings.reminder_push_enabled) {
      changes.reminder_push_enabled = isPushEnabled;
    }
    if (!hasSameDays(newDays, storedDays)) {
      changes.reminder_days_before_deadline = newDays;
    }
    return changes;
  }

  /** Forget the draft, so every field shows the stored value. */
  function showStoredSettings() {
    setDraft(emptyDraft);
    setIsOtherDaysChecked(false);
    setIsSaveRefused(false);
  }

  /** Check the form and send the changed fields once. */
  async function save(): Promise<void> {
    if (isSavingRef.current) {
      return;
    }
    clearCloseResult();
    changeMutation.reset();
    if (chosenDays === null || chosenDays.length === 0) {
      setIsSaveRefused(true);
      focusErrorSummary();
      return;
    }
    const changes = getChanges(chosenDays);
    if (Object.keys(changes).length === 0) {
      showStoredSettings();
      showCloseResult("unchanged", () => null);
      return;
    }

    isSavingRef.current = true;
    setIsSaveRefused(false);
    try {
      await changeMutation.mutateAsync(changes);
      showStoredSettings();
      showCloseResult("saved", () => null);
    } catch {
      // The mutation keeps the error for the page, and the draft stays.
    } finally {
      isSavingRef.current = false;
    }
  }

  // After a 401 or for a deleted account the login page loads.
  const { error } = changeMutation;
  const saveError =
    isEndedSessionError(error) || isAccountDeletedError(error) ? null : error;

  return {
    isEmailEnabled,
    isPushEnabled,
    isDayChecked,
    otherDaysText,
    daysError,
    isErrorSummaryShown: daysError !== null && isSaveRefused,
    errorSummaryRef,
    saveResult: closeResult,
    saveError,
    isSaving: changeMutation.isPending,
    changeEmail: (isEnabled: boolean) => {
      changeDraft({ isEmailEnabled: isEnabled });
    },
    changePush: (isEnabled: boolean) => {
      changeDraft({ isPushEnabled: isEnabled });
    },
    changeDay: (day: CommonReminderDay, isChecked: boolean) => {
      changeDraft({ checkedDays: { ...draft.checkedDays, [day]: isChecked } });
    },
    changeOtherDays: (text: string) => {
      changeDraft({ otherDaysText: text });
    },
    checkOtherDays: () => {
      setIsOtherDaysChecked(true);
    },
    save,
  };
}
