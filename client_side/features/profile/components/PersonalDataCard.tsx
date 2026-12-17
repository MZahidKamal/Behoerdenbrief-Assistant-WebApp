"use client";

/**
 * The personal data card of the profile page (SCREENS S-13; PRD A-04):
 * a read view of name, date of birth and address, and the edit form
 * behind the "Edit personal data" button.
 */
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  PersonalDataForm,
  type PersonalDataFormCloseResult,
} from "@/features/profile/components/PersonalDataForm";
import { buildPersonalDataFormValues } from "@/features/profile/personal-data-form-schema";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";

// The status text after the form closed; a Cancel needs no text.
const statusTextKeys = {
  saved: "savedText",
  unchanged: "noChangesText",
  cancelled: undefined,
} as const satisfies Record<
  PersonalDataFormCloseResult,
  "savedText" | "noChangesText" | undefined
>;

// How long the status text stays after the form closed (MEMORY D-240).
const statusTextDisplayMilliseconds = 5000;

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
 * @returns The card with the read view or the edit form.
 */
export function PersonalDataCard({ getCurrentTime }: PersonalDataCardProps) {
  const translateProfile = useTranslations("profile");
  const translateRegistration = useTranslations("registration");
  const ownAccountQuery = useOwnAccount();
  const editButtonRef = useRef<HTMLButtonElement>(null);
  // The closed form whose Edit button already took the focus.
  const focusedClosedFormCountRef = useRef(0);
  const [isEditing, setIsEditing] = useState(false);
  const [closeResult, setCloseResult] =
    useState<PersonalDataFormCloseResult | null>(null);
  const [closedFormCount, setClosedFormCount] = useState(0);

  // After each close of the form, the focus goes back to the Edit button
  // once it is on the page again, and only once per close.
  useEffect(() => {
    const editButtonElement = editButtonRef.current;
    if (
      closedFormCount === focusedClosedFormCountRef.current ||
      editButtonElement === null
    ) {
      return;
    }
    focusedClosedFormCountRef.current = closedFormCount;
    editButtonElement.focus();
  });

  // The status text clears itself after a while, so an old result does not
  // stay on the page; each close starts the time again.
  useEffect(() => {
    if (closeResult === null) {
      return;
    }
    const statusClearTimeoutId = setTimeout(() => {
      setCloseResult(null);
    }, statusTextDisplayMilliseconds);
    return () => {
      clearTimeout(statusClearTimeoutId);
    };
  }, [closeResult, closedFormCount]);

  const ownAccount = ownAccountQuery.data;
  if (ownAccount === undefined) {
    return null;
  }

  // Open the form; an old status text goes away.
  function openForm() {
    setCloseResult(null);
    setIsEditing(true);
  }

  // Close the form and keep how it closed for the status text.
  function closeForm(formCloseResult: PersonalDataFormCloseResult) {
    setIsEditing(false);
    setCloseResult(formCloseResult);
    setClosedFormCount((previousCount) => previousCount + 1);
  }

  // The saved values, in the same form as the edit form shows them.
  const savedValues = buildPersonalDataFormValues(ownAccount);
  const statusTextKey =
    closeResult === null ? undefined : statusTextKeys[closeResult];

  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-col gap-2">
          <h2 className="text-h2 text-foreground">
            {translateProfile("personalDataTitle")}
          </h2>
          <p className="text-body text-foreground">
            {translateProfile("personalDataText")}
          </p>
        </div>

        {isEditing ? (
          <PersonalDataForm
            ownAccount={ownAccount}
            onClosed={closeForm}
            getCurrentTime={getCurrentTime}
          />
        ) : (
          <>
            <dl className="flex flex-col gap-3">
              <div>
                <dt className="text-small text-muted-foreground">
                  {translateProfile("nameLabel")}
                </dt>
                <dd className="text-body text-foreground">
                  {`${savedValues.firstName} ${savedValues.lastName}`}
                </dd>
              </div>
              <div>
                <dt className="text-small text-muted-foreground">
                  {translateRegistration("dateOfBirthLabel")}
                </dt>
                <dd className="text-body text-foreground">
                  {savedValues.dateOfBirth}
                </dd>
              </div>
              <div>
                <dt className="text-small text-muted-foreground">
                  {translateProfile("addressLabel")}
                </dt>
                {/* The address is German text (UI_DESIGN §12). */}
                <dd lang="de" className="text-body text-foreground">
                  {`${savedValues.addressLine}, ${savedValues.postalCode} ${savedValues.city}`}
                </dd>
              </div>
            </dl>
            <Button
              ref={editButtonRef}
              type="button"
              variant="outline"
              className="self-start"
              onClick={openForm}
            >
              {translateProfile("editButton")}
            </Button>
          </>
        )}

        {/* The result of the last close, after the Edit button; screen
            readers read it out. */}
        <p role="status" className="text-body text-foreground">
          {statusTextKey === undefined ? "" : translateProfile(statusTextKey)}
        </p>
      </CardContent>
    </Card>
  );
}
