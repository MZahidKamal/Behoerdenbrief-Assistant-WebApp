"use client";

/**
 * The security section of the profile page (SCREENS S-13; PRD A-02): the
 * "Change password" button and the password change form behind it, then
 * 2FA on and off (PRD A-03, MEMORY D-292).
 */
import { KeyRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  PasswordChangeForm,
  type PasswordChangeFormCloseResult,
} from "@/features/profile/components/PasswordChangeForm";
import { ProfileSection } from "@/features/profile/components/ProfileSection";
import { ProfileStatusRegion } from "@/features/profile/components/ProfileStatusRegion";
import { TwoFactorSettings } from "@/features/profile/components/TwoFactorSettings";
import { useOwnTotpFactor } from "@/features/profile/hooks/useOwnTotpFactor";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { useFormCloseStatus } from "@/lib/useFormCloseStatus";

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
 * @returns The section with the button, the open password change form and
 *   the 2FA settings.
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

  // Ask Supabase Auth again whether 2FA is on; it throws when the state
  // cannot load, so an unknown state never counts as "off".
  async function loadIsSecondFactorCodeRequired(): Promise<boolean> {
    const { data: totpFactorId } = await ownTotpFactorQuery.refetch({
      throwOnError: true,
    });
    return typeof totpFactorId === "string";
  }

  const statusTextKey =
    closeResult === null ? undefined : statusTextKeys[closeResult];

  return (
    <ProfileSection
      titleId="profile-security-title"
      title={translateProfile("securityTitle")}
      text={translateProfile("securityText")}
      actions={
        <>
          {/* Hidden while the form is open, not removed: nobody reaches
              the button then, and it takes the focus back on close. */}
          <div hidden={isChangingPassword} className="mt-5">
            <Button
              ref={changePasswordButtonRef}
              type="button"
              variant="outline"
              onClick={openForm}
            >
              <KeyRound aria-hidden="true" />
              {translateProfile("changePasswordButton")}
            </Button>
          </div>
          <ProfileStatusRegion
            text={
              statusTextKey === undefined
                ? undefined
                : translateProfile(statusTextKey)
            }
            kind="success"
            className="not-empty:mt-3"
          />
        </>
      }
    >
      <div className="grid min-w-0 content-start gap-8">
        {isChangingPassword && (
          <PasswordChangeForm
            email={ownAccount.email}
            isSecondFactorCodeRequired={
              typeof ownTotpFactorQuery.data === "string"
            }
            loadIsSecondFactorCodeRequired={
              ownTotpFactorQuery.data === undefined
                ? loadIsSecondFactorCodeRequired
                : undefined
            }
            onClosed={closeForm}
          />
        )}

        {/* 2FA on and off (PRD A-03, MEMORY D-292). */}
        <TwoFactorSettings />
      </div>
    </ProfileSection>
  );
}
