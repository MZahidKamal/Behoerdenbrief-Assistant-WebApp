"use client";

/**
 * The 2FA part of the security card (SCREENS S-13; PRD A-03; SECURITY
 * §4.1): 2FA on and off with an authenticator app (TOTP). It uses only
 * Design System v1.1 parts; its own look comes later (MEMORY D-292).
 */
import { Eye, EyeOff } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LoadingText } from "@/components/ui/LoadingText";
import { TotpCodeForm } from "@/features/profile/components/TotpCodeForm";
import { useFormCloseStatus } from "@/features/profile/hooks/useFormCloseStatus";
import { useOwnTotpFactor } from "@/features/profile/hooks/useOwnTotpFactor";
import {
  useCancelTotpSetup,
  useConfirmTotpSetup,
  useStartTotpSetup,
  useTurnOffTotp,
} from "@/features/profile/hooks/useTotpFactorChanges";
import {
  getLoginErrorKind,
  SecondFactorCodeError,
} from "@/features/users/login-errors";
import { useApiErrorText } from "@/lib/api";

/** How a 2FA change ended. */
type TwoFactorChangeResult = "turnedOn" | "turnedOff" | "cancelled";

// The status text after a change; a Cancel needs no text.
const statusTextKeys = {
  turnedOn: "twoFactorTurnedOnText",
  turnedOff: "twoFactorTurnedOffText",
  cancelled: undefined,
} as const satisfies Record<
  TwoFactorChangeResult,
  "twoFactorTurnedOnText" | "twoFactorTurnedOffText" | undefined
>;

// The ids of the setup key field and of the two code fields.
const secretFieldId = "two-factor-setup-key";
const secretHintId = `${secretFieldId}-hint`;
const setupCodeFieldId = "two-factor-setup-code";
const turnOffCodeFieldId = "two-factor-turn-off-code";

/** Tell whether an error is a wrong or expired code. */
function isWrongCodeError(error: Error): boolean {
  return (
    error instanceof SecondFactorCodeError &&
    getLoginErrorKind(error.status) === "invalid_login"
  );
}

/** Props of the TwoFactorSettings component. */
export type TwoFactorSettingsProps = {
  /**
   * The heading level of the title: `h3` inside the profile security card,
   * `h2` on the admin 2FA page (SCREENS S-16). The look stays the same.
   */
  titleLevel?: "h2" | "h3";
  /** Called after a good setup code turned 2FA on. */
  onTurnedOn?: () => void;
};

/**
 * The 2FA settings: the state (on or off) with one button, the setup with
 * the QR code, and the code check before turning off.
 *
 * @param props - The component props.
 * @param props.titleLevel - The heading level of the title; `h3` if not given.
 * @param props.onTurnedOn - Called after 2FA was turned on.
 * @returns The 2FA part of the security card.
 */
export function TwoFactorSettings({
  titleLevel = "h3",
  onTurnedOn,
}: TwoFactorSettingsProps = {}) {
  const TitleElement = titleLevel;
  const translateProfile = useTranslations("profile");
  const translateError = useTranslations("errors");
  const getApiErrorText = useApiErrorText();
  const ownTotpFactorQuery = useOwnTotpFactor();
  const startTotpSetup = useStartTotpSetup();
  const confirmTotpSetup = useConfirmTotpSetup();
  const cancelTotpSetup = useCancelTotpSetup();
  const turnOffTotp = useTurnOffTotp();
  const changeButtonRef = useRef<HTMLButtonElement>(null);
  const [isTurningOff, setIsTurningOff] = useState(false);
  const [isSecretVisible, setIsSecretVisible] = useState(false);
  // After each change the focus goes back to the button, and the status
  // text clears itself after a while.
  const { closeResult, showCloseResult, clearCloseResult } =
    useFormCloseStatus<TwoFactorChangeResult>();

  /** Give the text of an error alert, or undefined for no alert. */
  function getChangeErrorText(error: Error | null): string | undefined {
    if (error === null) {
      return undefined;
    }
    if (error instanceof SecondFactorCodeError) {
      const loginErrorKind = getLoginErrorKind(error.status);
      // A wrong code is shown at its field instead.
      return loginErrorKind === "invalid_login"
        ? undefined
        : translateError(loginErrorKind);
    }
    return getApiErrorText(error);
  }

  // Close the setup or the turn-off form and show how it ended.
  function closeChange(changeResult: TwoFactorChangeResult) {
    startTotpSetup.reset();
    setIsTurningOff(false);
    setIsSecretVisible(false);
    showCloseResult(changeResult, () => changeButtonRef.current);
  }

  function startSetup() {
    clearCloseResult();
    startTotpSetup.mutate();
  }

  function openTurnOff() {
    clearCloseResult();
    turnOffTotp.reset();
    setIsTurningOff(true);
  }

  const totpSetup = startTotpSetup.data;
  const verifiedFactorId = ownTotpFactorQuery.data;
  const statusTextKey =
    closeResult === null ? undefined : statusTextKeys[closeResult];
  const changeErrorText = getChangeErrorText(
    startTotpSetup.error ?? confirmTotpSetup.error ?? turnOffTotp.error,
  );

  /** Render the part under the title: loading, error, setup, or state. */
  function renderContent() {
    if (ownTotpFactorQuery.isPending) {
      return <LoadingText text={translateProfile("twoFactorLoadingText")} />;
    }
    if (ownTotpFactorQuery.isError) {
      return (
        <Alert variant="error">
          <AlertTitle>{translateProfile("twoFactorErrorTitle")}</AlertTitle>
          <AlertDescription>
            {getChangeErrorText(ownTotpFactorQuery.error)}
          </AlertDescription>
        </Alert>
      );
    }

    if (totpSetup !== undefined) {
      const setupFactorId = totpSetup.factorId;
      return (
        <div className="flex flex-col gap-5">
          <p className="text-body text-foreground">
            {translateProfile("twoFactorSetupText")}
          </p>
          {/* The QR code as an image from a data: URL: an image cannot run
              script, so the SVG from Supabase Auth is never put into the
              page as markup (MEMORY D-292). */}
          {/* eslint-disable-next-line @next/next/no-img-element -- a data: URL needs no image optimisation */}
          <img
            src={totpSetup.qrCodeImageSource}
            alt={translateProfile("twoFactorQrCodeAlt")}
            width={192}
            height={192}
            className="self-start rounded-md border border-border"
          />
          <div className="flex flex-col gap-2">
            <Label htmlFor={secretFieldId}>
              {translateProfile("twoFactorSecretLabel")}
            </Label>
            <p id={secretHintId} className="text-small text-muted-foreground">
              {translateProfile("twoFactorSecretHint")}
            </p>
            {/* The key stays hidden like a password until the user shows
                it (UI_DESIGN §11). */}
            <div className="relative">
              <Input
                id={secretFieldId}
                type={isSecretVisible ? "text" : "password"}
                readOnly
                autoComplete="off"
                className="pr-12"
                aria-describedby={secretHintId}
                value={totpSetup.secret}
              />
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="absolute top-0 right-0"
                aria-label={translateProfile(
                  isSecretVisible
                    ? "hideTwoFactorSecret"
                    : "showTwoFactorSecret",
                )}
                onClick={() => {
                  setIsSecretVisible((wasVisible) => !wasVisible);
                }}
              >
                {isSecretVisible ? (
                  <EyeOff aria-hidden="true" />
                ) : (
                  <Eye aria-hidden="true" />
                )}
              </Button>
            </div>
          </div>
          <TotpCodeForm
            fieldId={setupCodeFieldId}
            submitText={translateProfile("confirmTwoFactorButton")}
            isPending={confirmTotpSetup.isPending}
            onSubmitCode={(code, showWrongCode) => {
              confirmTotpSetup.mutate(
                { factorId: setupFactorId, code },
                {
                  onSuccess: () => {
                    closeChange("turnedOn");
                    onTurnedOn?.();
                  },
                  onError: (error) => {
                    if (isWrongCodeError(error)) {
                      showWrongCode();
                    }
                  },
                },
              );
            }}
            onCancelled={() => {
              // The unverified factor goes away, so it never counts.
              cancelTotpSetup.mutate(setupFactorId);
              confirmTotpSetup.reset();
              closeChange("cancelled");
            }}
          />
        </div>
      );
    }

    if (isTurningOff && typeof verifiedFactorId === "string") {
      return (
        <div className="flex flex-col gap-5">
          <p className="text-body text-foreground">
            {translateProfile("twoFactorTurnOffText")}
          </p>
          <TotpCodeForm
            fieldId={turnOffCodeFieldId}
            submitText={translateProfile("turnOffTwoFactorButton")}
            isPending={turnOffTotp.isPending}
            onSubmitCode={(code, showWrongCode) => {
              turnOffTotp.mutate(
                { factorId: verifiedFactorId, code },
                {
                  onSuccess: () => {
                    closeChange("turnedOff");
                  },
                  onError: (error) => {
                    if (isWrongCodeError(error)) {
                      showWrongCode();
                    }
                  },
                },
              );
            }}
            onCancelled={() => {
              closeChange("cancelled");
            }}
          />
        </div>
      );
    }

    const isTwoFactorOn = typeof verifiedFactorId === "string";
    return (
      <div className="flex flex-col gap-4">
        <p className="text-body text-foreground">
          {translateProfile(
            isTwoFactorOn ? "twoFactorOnText" : "twoFactorOffText",
          )}
        </p>
        <Button
          ref={changeButtonRef}
          type="button"
          variant="outline"
          className="self-start"
          isLoading={startTotpSetup.isPending}
          onClick={isTwoFactorOn ? openTurnOff : startSetup}
        >
          {translateProfile(
            isTwoFactorOn ? "turnOffTwoFactorButton" : "turnOnTwoFactorButton",
          )}
        </Button>
      </div>
    );
  }

  return (
    <section
      aria-labelledby="two-factor-title"
      className="flex flex-col gap-4"
    >
      <TitleElement id="two-factor-title" className="text-h3 text-foreground">
        {translateProfile("twoFactorTitle")}
      </TitleElement>

      {/* Every error except a wrong code shows the text of its kind. */}
      {changeErrorText !== undefined && (
        <Alert variant="error">
          <AlertTitle>{translateProfile("twoFactorErrorTitle")}</AlertTitle>
          <AlertDescription>{changeErrorText}</AlertDescription>
        </Alert>
      )}

      {renderContent()}

      {/* The result of the last change; screen readers read it out. */}
      <p role="status" className="text-body text-foreground">
        {statusTextKey === undefined ? "" : translateProfile(statusTextKey)}
      </p>
    </section>
  );
}
