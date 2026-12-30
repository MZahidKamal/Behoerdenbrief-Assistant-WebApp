"use client";

/**
 * The card "Push on your devices" of the reminder settings page (SCREENS
 * S-14; PRD N-02, P-03; TASKS T-323): the state of this device with one
 * button, and the list of all devices. A basic part (SCREENS §2.4). The rules
 * are in `usePushDevice` and `push-device.ts`.
 */
import { useTranslations } from "next-intl";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { LoadingText } from "@/components/ui/LoadingText";
import {
  usePushDevice,
  type PushDeviceState,
} from "@/features/notifications/hooks/usePushDevice";
import {
  isPushOffError,
  type PushDevice,
} from "@/features/notifications/push-subscription-requests";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { ApiError, useApiErrorText } from "@/lib/api";
import { formatTimeStampAsGermanDate } from "@/lib/german-date";
import { retryAndMoveFocus } from "@/lib/retry-focus";
import {
  isAccountDeletedError,
  isEndedSessionError,
  isSecondFactorMissingError,
} from "@/lib/session-end";
import { useFocusAfterCardLeft } from "@/lib/useFocusAfterCardLeft";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

const titleId = "push-devices-title";
const listTitleId = "push-devices-list-title";
const retryButtonId = "push-devices-retry";

// The text of each state; "loading" has its own element.
const stateTextKeys = {
  unsupported: "unsupportedText",
  home_screen_needed: "homeScreenText",
  denied: "deniedText",
  server_off: "serverOffText",
  on: "onText",
  renewal_needed: "renewalText",
  off: "offText",
} as const satisfies Record<Exclude<PushDeviceState, "loading">, string>;

/**
 * Give an error that the card shows. After some errors ExpiredSessionHandler
 * leads the user away, and a server without push has its own state text.
 */
function getShownError(error: Error | null): Error | null {
  return error === null ||
    isEndedSessionError(error) ||
    isAccountDeletedError(error) ||
    isSecondFactorMissingError(error) ||
    isPushOffError(error)
    ? null
    : error;
}

/** The error of one action. */
function ActionError({ title, error }: { title: string; error: Error | null }) {
  const translateDevices = useTranslations("pushDevices");
  const getApiErrorText = useApiErrorText();
  const shownError = getShownError(error);
  if (shownError === null) {
    return null;
  }
  return (
    <Alert variant="error">
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        {/* An error of the browser can hold details, so its text never shows. */}
        {shownError instanceof ApiError
          ? getApiErrorText(shownError)
          : translateDevices("browserErrorText")}
      </AlertDescription>
    </Alert>
  );
}

/** The props of one device in the list. */
type PushDeviceItemProps = {
  device: PushDevice;
  isCurrentDevice: boolean;
  isRemoving: boolean;
  onRemove: () => void;
};

/** One device with its "Remove" button. */
function PushDeviceItem({
  device,
  isCurrentDevice,
  isRemoving,
  onRemove,
}: PushDeviceItemProps) {
  const translateDevices = useTranslations("pushDevices");
  const deviceName =
    device.device_description ?? translateDevices("unknownDevice");
  const date = formatTimeStampAsGermanDate(device.created_at);
  return (
    <li className="flex min-w-0 flex-wrap items-center justify-between gap-3">
      <div className="min-w-0 text-body text-foreground">
        <p className="font-medium break-words">{deviceName}</p>
        {isCurrentDevice && <p>{translateDevices("currentDevice")}</p>}
        <p className="text-small">{translateDevices("addedText", { date })}</p>
      </div>
      <Button
        type="button"
        variant="outline"
        aria-label={translateDevices("removeLabel", {
          device: deviceName,
          date,
        })}
        isLoading={isRemoving}
        focusableWhenDisabled
        onClick={onRemove}
      >
        {translateDevices("removeButton")}
      </Button>
    </li>
  );
}

/** The state of this device, its button and the list. */
function PushDevicesContent({ isAccountOn }: { isAccountOn: boolean }) {
  const translateDevices = useTranslations("pushDevices");
  const getApiErrorText = useApiErrorText();
  const pushDevice = usePushDevice();
  const { state, listQuery, turnOnMutation, turnOffMutation, removeMutation } =
    pushDevice;
  const {
    error: listError,
    isRequestRunning,
    errorCount,
  } = useQueryErrorWithRetry(listQuery);
  const shownListError = getShownError(listError);
  const devices = listQuery.data?.items;
  const deviceFocusHandlers = useFocusAfterCardLeft(state, titleId);
  const listFocusHandlers = useFocusAfterCardLeft(devices, listTitleId);

  const isOn = state === "on";
  const canTurnOn = state === "off" || state === "renewal_needed";
  const hasAccountError = turnOnMutation.data === "account_not_changed";

  return (
    <CardContent className="flex min-w-0 flex-col gap-5">
      <h2
        id={titleId}
        tabIndex={-1}
        className="text-h2 wrap-break-word text-foreground"
      >
        {translateDevices("title")}
      </h2>
      <p className="text-body text-foreground">
        {translateDevices("introText")}
      </p>

      <div className="flex min-w-0 flex-col gap-5" {...deviceFocusHandlers}>
        <ActionError
          title={translateDevices("turnOnErrorTitle")}
          error={turnOnMutation.error}
        />
        <ActionError
          title={translateDevices("turnOffErrorTitle")}
          error={turnOffMutation.error}
        />
        {hasAccountError && isOn && !isAccountOn && (
          <Alert variant="error">
            <AlertTitle>{translateDevices("accountErrorTitle")}</AlertTitle>
            <AlertDescription>
              {translateDevices("accountOffText")}
            </AlertDescription>
          </Alert>
        )}

        {state === "loading" && (
          <LoadingText text={translateDevices("loadingText")} />
        )}
        {/* Always in the page, so a screen reader reads each change. */}
        <div role="status" className="grid gap-2 text-body text-foreground">
          {state !== "loading" && (
            <p>{translateDevices(stateTextKeys[state])}</p>
          )}
          {state === "off" && turnOnMutation.data === "not_allowed" && (
            <p>{translateDevices("notAllowedText")}</p>
          )}
          {isOn &&
            !isAccountOn &&
            !hasAccountError &&
            !turnOnMutation.isPending && (
              <p>{translateDevices("accountOffText")}</p>
            )}
        </div>

        {/* One button for both, so it keeps the focus after a click. */}
        {(isOn || canTurnOn) && (
          <Button
            type="button"
            variant={isOn ? "outline" : "default"}
            className="md:self-start"
            isLoading={turnOnMutation.isPending || turnOffMutation.isPending}
            focusableWhenDisabled
            onClick={isOn ? pushDevice.turnOff : pushDevice.turnOn}
          >
            {translateDevices(isOn ? "turnOffButton" : "turnOnButton")}
          </Button>
        )}
      </div>

      <div className="flex min-w-0 flex-col gap-4" {...listFocusHandlers}>
        <h3
          id={listTitleId}
          tabIndex={-1}
          className="text-h3 wrap-break-word text-foreground"
        >
          {translateDevices("listTitle")}
        </h3>
        <ActionError
          title={translateDevices("removeErrorTitle")}
          error={removeMutation.error}
        />
        {shownListError !== null && (
          <div className="grid justify-items-start gap-4">
            <Alert key={errorCount} variant="error">
              <AlertTitle>{translateDevices("listErrorTitle")}</AlertTitle>
              <AlertDescription>
                {getApiErrorText(shownListError)}
              </AlertDescription>
            </Alert>
            <Button
              id={retryButtonId}
              type="button"
              variant="outline"
              isLoading={isRequestRunning}
              onClick={() =>
                void retryAndMoveFocus(
                  listQuery.refetch,
                  retryButtonId,
                  listTitleId,
                )
              }
            >
              {translateDevices("retryButton")}
            </Button>
          </div>
        )}
        {devices === undefined && shownListError === null && (
          <LoadingText text={translateDevices("listLoadingText")} />
        )}
        {devices?.length === 0 && (
          <p className="text-body text-foreground">
            {translateDevices("emptyText")}
          </p>
        )}
        {devices !== undefined && devices.length > 0 && (
          <ul aria-labelledby={listTitleId} className="grid min-w-0 gap-4">
            {devices.map((device) => (
              <PushDeviceItem
                key={device.id}
                device={device}
                isCurrentDevice={device.id === pushDevice.currentDeviceId}
                isRemoving={
                  removeMutation.isPending &&
                  removeMutation.variables === device.id
                }
                onRemove={() => {
                  pushDevice.removeDevice(device.id);
                }}
              />
            ))}
          </ul>
        )}
        <p role="status" className="text-body text-foreground">
          {removeMutation.isSuccess && translateDevices("removedText")}
        </p>
      </div>
    </CardContent>
  );
}

/**
 * The card with the devices of the user.
 *
 * @returns The card, or nothing before the account is known: UserRouteGuard
 *   shows the loading text and the errors of the account.
 */
export function PushDevicesCard() {
  const ownAccount = useOwnAccount(false).data;
  if (ownAccount === undefined) {
    return null;
  }
  return (
    <Card variant="glass">
      <PushDevicesContent
        isAccountOn={ownAccount.notification_settings.reminder_push_enabled}
      />
    </Card>
  );
}
