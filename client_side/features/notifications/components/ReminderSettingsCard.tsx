"use client";

/**
 * The form of the reminder settings page (SCREENS S-14; PRD N-01 to N-04):
 * reminders by email and by push message, and the days before a deadline. A
 * read-only account can use it too (PRD B-09). The devices with push messages
 * are in PushDevicesCard.
 */
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useReminderSettingsForm } from "@/features/notifications/hooks/useReminderSettingsForm";
import {
  commonReminderDays,
  type CommonReminderDay,
} from "@/features/notifications/reminder-days";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import { useApiErrorText } from "@/lib/api";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";

const emailId = "reminder-email";
const pushId = "reminder-push";
const daysErrorId = "reminder-days-error";
const otherDaysId = "reminder-other-days";

/** Give the id of the checkbox of a day. */
function getDayId(day: CommonReminderDay): string {
  return `reminder-day-${day}`;
}

/** The props of one checkbox with its label. */
type LabelledCheckboxProps = {
  id: string;
  isChecked: boolean;
  /** True while a save runs: the box shows its value but does not change. */
  isReadOnly: boolean;
  onChange: (isChecked: boolean) => void;
  /** The label. */
  children: ReactNode;
};

/** One checkbox with its label. */
function LabelledCheckbox({
  id,
  isChecked,
  isReadOnly,
  onChange,
  children,
}: LabelledCheckboxProps) {
  return (
    <div className="flex min-w-0 items-start gap-3">
      {/* A native button carries the id, so a link of the error summary
          moves the focus to the visible box. */}
      <Checkbox
        id={id}
        nativeButton
        render={<button type="button" />}
        checked={isChecked}
        readOnly={isReadOnly}
        onCheckedChange={(isNowChecked) => {
          onChange(isNowChecked);
        }}
        className="mt-px"
        aria-labelledby={`${id}-label`}
      />
      <Label
        id={`${id}-label`}
        htmlFor={id}
        className="text-small font-normal text-foreground"
      >
        {children}
      </Label>
    </div>
  );
}

/** The form for the settings of a loaded account. */
function ReminderSettingsForm({
  storedSettings,
}: {
  storedSettings: OwnAccount["notification_settings"];
}) {
  const translateReminders = useTranslations("reminderSettings");
  const getApiErrorText = useApiErrorText();
  const { errorSummaryRef, ...settingsForm } =
    useReminderSettingsForm(storedSettings);
  const { daysError, saveError, saveResult, isSaving } = settingsForm;

  const otherDaysErrorText =
    daysError === "wrongOtherDays"
      ? translateReminders("otherDaysErrorText")
      : undefined;
  const noDayText =
    daysError === "noDay" ? translateReminders("noDayText") : undefined;
  const summaryItem =
    otherDaysErrorText === undefined
      ? {
          targetId: getDayId(commonReminderDays[0]),
          fieldLabel: translateReminders("daysLegend"),
          errorText: noDayText ?? "",
        }
      : {
          targetId: otherDaysId,
          fieldLabel: translateReminders("otherDaysLabel"),
          errorText: otherDaysErrorText,
        };

  return (
    // The fields have no name, so the browser itself never sends them.
    <form
      noValidate
      method="post"
      aria-label={translateReminders("title")}
      onSubmit={(event) => {
        event.preventDefault();
        void settingsForm.save();
      }}
      className="flex min-w-0 flex-col gap-5"
    >
      {settingsForm.isErrorSummaryShown && (
        <ErrorSummary
          ref={errorSummaryRef}
          title={translateReminders("errorSummaryTitle")}
          items={[
            {
              targetId: summaryItem.targetId,
              text: translateReminders("errorSummaryItem", {
                fieldLabel: summaryItem.fieldLabel,
                errorText: summaryItem.errorText,
              }),
            },
          ]}
        />
      )}
      {saveError !== null && (
        <Alert variant="error">
          <AlertTitle>{translateReminders("saveErrorTitle")}</AlertTitle>
          <AlertDescription>{getApiErrorText(saveError)}</AlertDescription>
        </Alert>
      )}

      <LabelledCheckbox
        id={emailId}
        isChecked={settingsForm.isEmailEnabled}
        isReadOnly={isSaving}
        onChange={settingsForm.changeEmail}
      >
        {translateReminders("emailLabel")}
      </LabelledCheckbox>
      {/* For the whole account. It never asks for the permission of the
          browser; the button of PushDevicesCard does that. */}
      <LabelledCheckbox
        id={pushId}
        isChecked={settingsForm.isPushEnabled}
        isReadOnly={isSaving}
        onChange={settingsForm.changePush}
      >
        {translateReminders("pushLabel")}
      </LabelledCheckbox>

      {/* The days stay here while the email is off, so the user sees what
          will count after it is on again. */}
      <fieldset
        aria-describedby={noDayText === undefined ? undefined : daysErrorId}
        className="flex min-w-0 flex-col gap-3"
      >
        <legend className="mb-3 text-small font-medium text-foreground">
          {translateReminders("daysLegend")}
        </legend>
        {commonReminderDays.map((day) => (
          <LabelledCheckbox
            key={day}
            id={getDayId(day)}
            isChecked={settingsForm.isDayChecked(day)}
            isReadOnly={isSaving}
            onChange={(isChecked) => {
              settingsForm.changeDay(day, isChecked);
            }}
          >
            {translateReminders("dayLabel", { count: day })}
          </LabelledCheckbox>
        ))}
        <FieldMessages errorId={daysErrorId} errorText={noDayText} />
        <Field>
          <Label htmlFor={otherDaysId}>
            {translateReminders("otherDaysLabel")}
          </Label>
          <Input
            id={otherDaysId}
            type="text"
            autoComplete="off"
            value={settingsForm.otherDaysText}
            readOnly={isSaving}
            aria-invalid={otherDaysErrorText !== undefined || undefined}
            aria-describedby={joinDescriptionIds([
              otherDaysErrorText !== undefined && `${otherDaysId}-error`,
              `${otherDaysId}-hint`,
            ])}
            onChange={(event) => {
              settingsForm.changeOtherDays(event.target.value);
            }}
            onBlur={settingsForm.checkOtherDays}
          />
          <FieldMessages
            errorId={`${otherDaysId}-error`}
            errorText={otherDaysErrorText}
            hintId={`${otherDaysId}-hint`}
            hintText={translateReminders("otherDaysHint")}
          />
        </Field>
      </fieldset>

      {/* While the request runs, the button keeps the focus and still catches
          the mouse (MEMORY K-122). */}
      <Button
        type="submit"
        className="data-disabled:aria-busy:pointer-events-auto md:self-start"
        isLoading={isSaving}
        focusableWhenDisabled
        onMouseDown={keepFieldFocusOnMouseDown}
      >
        {translateReminders("saveButton")}
      </Button>
      <p role="status" className="text-body text-foreground">
        {saveResult === "saved" && translateReminders("savedText")}
        {saveResult === "unchanged" && translateReminders("noChangesText")}
      </p>
    </form>
  );
}

/**
 * The card of the reminder settings page.
 *
 * @returns The card, or nothing before the account is known: UserRouteGuard
 *   shows the loading text and the errors of the account.
 */
export function ReminderSettingsCard() {
  const translateReminders = useTranslations("reminderSettings");
  const ownAccount = useOwnAccount().data;
  if (ownAccount === undefined) {
    return null;
  }
  return (
    <Card variant="glass">
      <CardContent className="flex min-w-0 flex-col gap-5">
        <p className="text-body text-foreground">
          {translateReminders("introText")}
        </p>
        <p className="text-body text-foreground">
          {translateReminders("privacyText")}
        </p>
        <ReminderSettingsForm
          storedSettings={ownAccount.notification_settings}
        />
      </CardContent>
    </Card>
  );
}
