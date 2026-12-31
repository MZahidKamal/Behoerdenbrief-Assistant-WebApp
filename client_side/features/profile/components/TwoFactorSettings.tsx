"use client";

/**
 * The 2FA settings of the profile page and of the admin 2FA page
 * (SCREENS S-13 and S-16; PRD A-03; SECURITY §4.1): 2FA on and off with
 * an authenticator app (TOTP). They lie on a card on both pages, because
 * their colours are not allowed on the page background (MEMORY D-321).
 */
import { CircleCheck, Eye, EyeOff, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, FieldHint } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LoadingText } from "@/components/ui/LoadingText";
import { ProfileStatusRegion } from "@/features/profile/components/ProfileStatusRegion";
import { TotpCodeForm } from "@/features/profile/components/TotpCodeForm";
import { useOwnTotpFactor } from "@/features/profile/hooks/useOwnTotpFactor";
import {
  useCancelTotpSetup,
  useConfirmTotpSetup,
  useStartTotpSetup,
  useTurnOffTotp,
  type TotpSetup,
} from "@/features/profile/hooks/useTotpFactorChanges";
import {
  getLoginErrorKind,
  SecondFactorCodeError,
} from "@/features/users/login-errors";
import { useApiErrorText } from "@/lib/api";
import { cn } from "@/lib/class-name-merge";
import { keepFieldFocusOnMouseDown } from "@/lib/form-fields";
import { useOnPageLeave } from "@/lib/useClearSecretsOnLeave";
import { useFormCloseStatus } from "@/lib/useFormCloseStatus";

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

// The texts of the settings: 14px with a 22px line, 23px in Bengali
// (S-13 v2.3 design.html).
const settingsTextClassName =
  "text-body leading-[22px] text-muted-foreground [&:lang(bn)]:leading-[23px]";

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
   * The heading level and size of the title: `h3` inside the profile
   * security section, `h2` on the admin 2FA page (SCREENS S-16).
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
  // The key and the QR code; only the open setup keeps them.
  const [totpSetup, setTotpSetup] = useState<TotpSetup | null>(null);
  const hasLeftSetupRef = useRef(false);
  const startTotpSetup = useStartTotpSetup((setup) => {
    if (!hasLeftSetupRef.current) {
      setTotpSetup(setup);
    }
  });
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

  // Leaving the page cancels the setup on this device (MEMORY K-137), also
  // one whose key is still on its way. A running confirmation goes on; an
  // unconfirmed factor never counts, and the next start removes it.
  useOnPageLeave(() => {
    hasLeftSetupRef.current = true;
    setTotpSetup(null);
    setIsSecretVisible(false);
  });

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
    setTotpSetup(null);
    setIsTurningOff(false);
    setIsSecretVisible(false);
    showCloseResult(changeResult, () => changeButtonRef.current);
  }

  function startSetup() {
    clearCloseResult();
    hasLeftSetupRef.current = false;
    // The error of a setup that was left is not the error of this one.
    confirmTotpSetup.reset();
    startTotpSetup.mutate();
  }

  function openTurnOff() {
    clearCloseResult();
    turnOffTotp.reset();
    setIsTurningOff(true);
  }

  const verifiedFactorId = ownTotpFactorQuery.data;
  const isTwoFactorOn = typeof verifiedFactorId === "string";
  // After a return, a confirmation can still run. A new start would remove
  // the factor that it confirms.
  const isButtonBusy = startTotpSetup.isPending || confirmTotpSetup.isPending;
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

    if (totpSetup !== null) {
      const setupFactorId = totpSetup.factorId;
      return (
        <TotpCodeForm
          fieldId={setupCodeFieldId}
          submitText={translateProfile("confirmTwoFactorButton")}
          introduction={
            <p className={settingsTextClassName}>
              {translateProfile("twoFactorSetupText")}
            </p>
          }
          sideContent={
            // Always white, so a phone reads the code in the dark theme too.
            <div className="rounded-card bg-white p-3 shadow-[0_0_0_1px_var(--border),0_12px_32px_-18px_rgb(11_18_32/.45)]">
              {/* The QR code as an image from a data: URL: an image cannot
                  run script, so the SVG from Supabase Auth is never put into
                  the page as markup (MEMORY D-292). */}
              {/* eslint-disable-next-line @next/next/no-img-element -- a data: URL needs no image optimisation */}
              <img
                src={totpSetup.qrCodeImageSource}
                alt={translateProfile("twoFactorQrCodeAlt")}
                width={192}
                height={192}
                className="block"
              />
            </div>
          }
          leadingField={
            <Field isInFieldRow className="md:pb-4 lg:pb-5">
              <Label htmlFor={secretFieldId}>
                {translateProfile("twoFactorSecretLabel")}
              </Label>
              {/* The key stays hidden like a password until the user shows
                  it (UI_DESIGN §11). */}
              <div className="relative">
                <Input
                  id={secretFieldId}
                  type={isSecretVisible ? "text" : "password"}
                  readOnly
                  autoComplete="off"
                  className="pr-11 font-mono font-normal tracking-[0.06em]"
                  aria-describedby={secretHintId}
                  value={totpSetup.secret}
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="absolute inset-y-0 right-2 my-auto size-8 pointer-coarse:right-0 pointer-coarse:size-11"
                  aria-controls={secretFieldId}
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
              <FieldHint id={secretHintId}>
                {translateProfile("twoFactorSecretHint")}
              </FieldHint>
            </Field>
          }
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
      );
    }

    if (isTurningOff && typeof verifiedFactorId === "string") {
      return (
        <TotpCodeForm
          fieldId={turnOffCodeFieldId}
          submitText={translateProfile("turnOffTwoFactorButton")}
          introduction={
            <p className={settingsTextClassName}>
              {translateProfile("twoFactorTurnOffText")}
            </p>
          }
          isDestructive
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
      );
    }

    return (
      <div className="grid min-w-0 justify-items-start gap-5">
        {isTwoFactorOn ? (
          <p className={cn(settingsTextClassName, "flex items-start gap-2")}>
            <CircleCheck
              aria-hidden="true"
              className="mt-[3px] size-4 shrink-0 text-success"
            />
            <span className="min-w-0">{translateProfile("twoFactorOnText")}</span>
          </p>
        ) : (
          <p className={settingsTextClassName}>
            {translateProfile("twoFactorOffText")}
          </p>
        )}
        <Button
          ref={changeButtonRef}
          type="button"
          variant="outline"
          isLoading={isButtonBusy}
          // The password form can be open above: without this, the error of
          // its empty field moves the button away under the mouse.
          onMouseDown={keepFieldFocusOnMouseDown}
          onClick={isTwoFactorOn ? openTurnOff : startSetup}
        >
          {/* While the setup starts, the spinner takes the icon's place. */}
          {!isTwoFactorOn && !isButtonBusy && (
            <ShieldCheck aria-hidden="true" />
          )}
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
      // Below the open password form: a 1px line and 32px above the title.
      className="min-w-0 not-first:pt-8 not-first:shadow-[inset_0_1px_0_var(--border)]"
    >
      <div className="grid min-w-0 gap-5">
        <div className="flex items-center gap-3">
          <span
            aria-hidden="true"
            className={cn(
              "grid size-9 shrink-0 place-items-center rounded-button",
              isTwoFactorOn
                ? "bg-success/14 text-success"
                : "bg-primary/14 text-accent-text",
            )}
          >
            <ShieldCheck className="size-[18px]" />
          </span>
          <TitleElement
            id="two-factor-title"
            className={cn(
              "min-w-0 text-foreground",
              titleLevel === "h2" ? "text-h2" : "text-h3",
            )}
          >
            {translateProfile("twoFactorTitle")}
          </TitleElement>
        </div>

        {/* Every error except a wrong code shows the text of its kind. */}
        {changeErrorText !== undefined && (
          <Alert variant="error">
            <AlertTitle>{translateProfile("twoFactorErrorTitle")}</AlertTitle>
            <AlertDescription>{changeErrorText}</AlertDescription>
          </Alert>
        )}

        {renderContent()}
      </div>

      {/* The result of the last change; always in the page, outside the
          grid, so it adds no space while it is empty. */}
      <ProfileStatusRegion
        text={
          statusTextKey === undefined
            ? undefined
            : translateProfile(statusTextKey)
        }
        kind="success"
        className="not-empty:mt-5"
      />
    </section>
  );
}
