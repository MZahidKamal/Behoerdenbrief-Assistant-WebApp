"use client";

/**
 * The personal data section of the profile page (SCREENS S-13; PRD A-04):
 * a read view of name, date of birth and address, and the edit form
 * behind the "Edit personal data" button.
 */
import { Pencil } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  PersonalDataForm,
  type PersonalDataFormCloseResult,
} from "@/features/profile/components/PersonalDataForm";
import { ProfileSection } from "@/features/profile/components/ProfileSection";
import { ProfileStatusRegion } from "@/features/profile/components/ProfileStatusRegion";
import { buildPersonalDataFormValues } from "@/features/profile/personal-data-form-schema";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { cn } from "@/lib/class-name-merge";
import { useFormCloseStatus } from "@/lib/useFormCloseStatus";

// One entry of the read view: the label, and 6px under it the value in
// 16px at weight 400 (S-13 v2.3 design.html). A long value wraps inside a
// word.
const readViewEntryClassName = "flex min-w-0 flex-col gap-1.5";
const readViewValueClassName =
  "text-lead font-normal wrap-anywhere text-foreground";

// The status text after the form closed; a Cancel needs no text.
const statusTextKeys = {
  saved: "savedText",
  unchanged: "noChangesText",
  cancelled: undefined,
} as const satisfies Record<
  PersonalDataFormCloseResult,
  "savedText" | "noChangesText" | undefined
>;

/** The props of the personal data card. */
type PersonalDataCardProps = {
  /** Gives the current time for the age check; tests pass a fixed time. */
  getCurrentTime?: () => Date;
};

/**
 * The personal data card. It shows nothing while the own account is not
 * known; under UserRouteGuard it is always known.
 *
 * The edit state comes only from clicks, never from render. The form is
 * on the page only while editing, so Save and Cancel remove it with its
 * typed values; a page that Next.js hid and shows again never brings an
 * old edit back (MEMORY D-237).
 *
 * @returns The section with the read view or the edit form.
 */
export function PersonalDataCard({ getCurrentTime }: PersonalDataCardProps) {
  const translateProfile = useTranslations("profile");
  const translateRegistration = useTranslations("registration");
  const ownAccountQuery = useOwnAccount();
  const editButtonRef = useRef<HTMLButtonElement>(null);
  const [isEditing, setIsEditing] = useState(false);
  // How the form closed last; after each close the focus goes back to the
  // Edit button, and the status text clears itself after a while.
  const { closeResult, showCloseResult, clearCloseResult } =
    useFormCloseStatus<PersonalDataFormCloseResult>();

  const ownAccount = ownAccountQuery.data;
  if (ownAccount === undefined) {
    return null;
  }

  // Open the form; an old status text goes away.
  function openForm() {
    clearCloseResult();
    setIsEditing(true);
  }

  // Close the form and keep how it closed for the status text.
  function closeForm(formCloseResult: PersonalDataFormCloseResult) {
    setIsEditing(false);
    showCloseResult(formCloseResult, () => editButtonRef.current);
  }

  // The saved values, in the same form as the edit form shows them.
  const savedValues = buildPersonalDataFormValues(ownAccount);
  const statusTextKey =
    closeResult === null ? undefined : statusTextKeys[closeResult];

  return (
    <ProfileSection
      titleId="profile-personal-data-title"
      title={translateProfile("personalDataTitle")}
      text={translateProfile("personalDataText")}
      actions={
        <>
          {/* Hidden while the form is open, not removed: nobody reaches
              the button then, and it takes the focus back on close. */}
          <div hidden={isEditing} className="mt-5">
            <Button
              ref={editButtonRef}
              type="button"
              variant="outline"
              onClick={openForm}
            >
              <Pencil aria-hidden="true" />
              {translateProfile("editButton")}
            </Button>
          </div>
          <ProfileStatusRegion
            text={
              statusTextKey === undefined
                ? undefined
                : translateProfile(statusTextKey)
            }
            kind={closeResult === "saved" ? "success" : "neutral"}
            className="not-empty:mt-3"
          />
        </>
      }
    >
      {isEditing ? (
        <PersonalDataForm
          ownAccount={ownAccount}
          onClosed={closeForm}
          getCurrentTime={getCurrentTime}
        />
      ) : (
        <dl className="grid content-start gap-5 md:grid-cols-3">
          <div className={readViewEntryClassName}>
            <dt className="text-small text-muted-foreground">
              {translateRegistration("firstNameLabel")}
            </dt>
            <dd className={readViewValueClassName}>{savedValues.firstName}</dd>
          </div>
          <div className={readViewEntryClassName}>
            <dt className="text-small text-muted-foreground">
              {translateRegistration("lastNameLabel")}
            </dt>
            <dd className={readViewValueClassName}>{savedValues.lastName}</dd>
          </div>
          <div className={readViewEntryClassName}>
            <dt className="text-small text-muted-foreground">
              {translateRegistration("dateOfBirthLabel")}
            </dt>
            <dd className={readViewValueClassName}>{savedValues.dateOfBirth}</dd>
          </div>
          {/* The address has its own row under a 1px line. */}
          <div
            className={cn(
              readViewEntryClassName,
              "pt-5 shadow-[inset_0_1px_0_var(--border)] md:col-span-3",
            )}
          >
            <dt className="text-small text-muted-foreground">
              {translateProfile("addressLabel")}
            </dt>
            {/* The address is German text (UI_DESIGN §12). */}
            <dd lang="de" className={readViewValueClassName}>
              {`${savedValues.addressLine}, ${savedValues.postalCode} ${savedValues.city}`}
            </dd>
          </div>
        </dl>
      )}
    </ProfileSection>
  );
}
