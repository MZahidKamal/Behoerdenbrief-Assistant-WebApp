"use client";

/**
 * Loads the own subscription for a page or a card (SCREENS §2.3): a loading
 * text, an error with "Try again", or the content.
 */
import { useTranslations } from "next-intl";
import { useId, type ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import { useSubscriptionOverview } from "@/features/billing/hooks/useSubscriptionOverview";
import type { SubscriptionOverview } from "@/features/billing/subscription-types";
import { useApiErrorText } from "@/lib/api";
import { retryAndMoveFocus } from "@/lib/retry-focus";
import {
  isAccountDeletedError,
  isEndedSessionError,
  isSecondFactorMissingError,
} from "@/lib/session-end";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

/** Props of {@link SubscriptionLoader}. */
export type SubscriptionLoaderProps = {
  /** The id of the title that takes the focus after a good "Try again". */
  titleId: string;
  /** Gives the content for the loaded subscription. */
  children: (subscriptionOverview: SubscriptionOverview) => ReactNode;
};

/**
 * The loading text, the error or the content of the own subscription. A
 * failed reload keeps the last content below the error.
 *
 * @param props - See {@link SubscriptionLoaderProps}.
 * @returns The state as elements.
 */
export function SubscriptionLoader({
  titleId,
  children,
}: SubscriptionLoaderProps) {
  const translateSubscription = useTranslations("subscription");
  const getApiErrorText = useApiErrorText();
  const retryButtonId = useId();
  const subscriptionQuery = useSubscriptionOverview();
  // While the request runs again, the last error stays, so the button stays
  // in the page and keeps the focus.
  const { error, isRequestRunning, errorCount } =
    useQueryErrorWithRetry(subscriptionQuery);
  const subscriptionOverview = subscriptionQuery.data;

  // After an ended session, a deleted account or a missing 2FA step,
  // ExpiredSessionHandler leads the user away.
  const isErrorShown =
    error !== null &&
    !isEndedSessionError(error) &&
    !isAccountDeletedError(error) &&
    !isSecondFactorMissingError(error);

  return (
    <>
      {isErrorShown && (
        <div className="flex flex-col items-start gap-4">
          {/* A new element for each error, so a screen reader also reads the
              same error a second time. */}
          <Alert key={errorCount} variant="error">
            <AlertTitle>{translateSubscription("loadErrorTitle")}</AlertTitle>
            <AlertDescription>{getApiErrorText(error)}</AlertDescription>
          </Alert>
          <Button
            id={retryButtonId}
            type="button"
            variant="outline"
            isLoading={isRequestRunning}
            onClick={() =>
              void retryAndMoveFocus(
                subscriptionQuery.refetch,
                retryButtonId,
                titleId,
              )
            }
          >
            {translateSubscription("retryButton")}
          </Button>
        </div>
      )}
      {subscriptionOverview !== undefined && children(subscriptionOverview)}
      {subscriptionOverview === undefined && !isErrorShown && (
        <LoadingText text={translateSubscription("loadingText")} />
      )}
    </>
  );
}
