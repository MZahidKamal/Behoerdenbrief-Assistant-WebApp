"use client";

/**
 * The security card of the profile page (SCREENS S-13; PRD A-02): the
 * "Change password" button and the password change form behind it, then
 * 2FA on and off (PRD A-03, MEMORY D-292).
 */
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  PasswordChangeForm,
  type PasswordChangeFormCloseResult,
} from "@/features/profile/components/PasswordChangeForm";
import { TwoFactorSettings } from "@/features/profile/components/TwoFactorSettings";
import { useFormCloseStatus } from "@/features/profile/hooks/useFormCloseStatus";
import { useOwnTotpFactor } from "@/features/profile/hooks/useOwnTotpFactor";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";

// The status text after the form closed; a Cancel needs no text.
const statusTextKeys = {
  saved: "passwordChangedText",
  cancelled: undefined,
} as const satisfies Record<
  PasswordChangeFormCloseResult,
  "passwordChangedText" | undefined
>;

/**
 * The security card. It shows nothing while the own account is not known;
 * under UserRouteGuard it is always known.
 *
 * The form state comes only from clicks, never from render. The form is
 * on the page only while it is open, so Save and Cancel remove it with
 * the typed passwords (MEMORY D-237).
 *
 * @returns The card with the button or the password change form.
 */
export function SecurityCard() {
  const translateProfile = useTranslations("profile");
  const ownAccountQuery = useOwnAccount();
  // A user with 2FA types a code in the password change (MEMORY D-292).
  const ownTotpFactorQuery = useOwnTotpFactor();
  const changePasswordButtonRef = useRef<HTMLButtonElement>(null);
  const [isChangingPassword, setIsChangingPassword] = useState(false);
  // How the form closed last; after each close the focus goes back to the
  // button, and the status text clears itself after a while.
  const { closeResult, showCloseResult, clearCloseResult } =
    useFormCloseStatus<PasswordChangeFormCloseResult>();

  const ownAccount = ownAccountQuery.data;
  if (ownAccount === undefined) {
    return null;
  }

  // Open the form; an old status text goes away.
  function openForm() {
    clearCloseResult();
    setIsChangingPassword(true);
  }

  // Close the form and keep how it closed for the status text.
  function closeForm(formCloseResult: PasswordChangeFormCloseResult) {
    setIsChangingPassword(false);
    showCloseResult(formCloseResult, () => changePasswordButtonRef.current);
  }

  const statusTextKey =
    closeResult === null ? undefined : statusTextKeys[closeResult];

  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-col gap-2">
          <h2 className="text-h2 text-foreground">
            {translateProfile("securityTitle")}
          </h2>
          <p className="text-body text-foreground">
            {translateProfile("securityText")}
          </p>
        </div>

        {isChangingPassword ? (
          <PasswordChangeForm
            email={ownAccount.email}
            isSecondFactorCodeRequired={
              typeof ownTotpFactorQuery.data === "string"
            }
            onClosed={closeForm}
          />
        ) : (
          <Button
            ref={changePasswordButtonRef}
            type="button"
            variant="outline"
            className="self-start"
            onClick={openForm}
          >
            {translateProfile("changePasswordButton")}
          </Button>
        )}

        {/* The result of the last close, after the button; screen readers
            read it out. */}
        <p role="status" className="text-body text-foreground">
          {statusTextKey === undefined ? "" : translateProfile(statusTextKey)}
        </p>

        {/* 2FA on and off (PRD A-03, MEMORY D-292). */}
        <TwoFactorSettings />
      </CardContent>
    </Card>
  );
}
