"use client";

/**
 * The message on the home page after the address was saved (SCREENS S-08,
 * S-09; MEMORY D-327): the free trial started, there is no plan, or only
 * that the profile is complete. It shows once and takes no focus.
 */
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { linkClassName } from "@/components/ui/button";
import { useSubscriptionOverview } from "@/features/billing/hooks/useSubscriptionOverview";
import {
  getProfileCompletedMessage,
  type ProfileCompletedMessageContent,
} from "@/features/billing/subscription-display";
import { subscriptionPath } from "@/features/billing/subscription-types";
import {
  hasProfileCompletionMark,
  removeProfileCompletionMark,
} from "@/features/users/profile-completion-mark";
import { formatTimeStampAsGermanDate } from "@/lib/german-date";

/** The region of the message; its text comes when the plan is known. */
function MessageRegion() {
  const translateMessage = useTranslations("profileCompletedMessage");
  const { data, isPending } = useSubscriptionOverview();
  // Chosen once, during render (React's pattern for a state that depends on
  // new data): a later reload never changes the text, so a screen reader
  // hears it once.
  const [message, setMessage] = useState<ProfileCompletedMessageContent | null>(
    null,
  );
  if (message === null && !isPending) {
    setMessage(getProfileCompletedMessage(data));
  }

  // The region is there first and empty; a screen reader reads a text that
  // comes into it later.
  return (
    <div role="status">
      {message !== null && (
        <Alert variant="info">
          <AlertTitle>
            {translateMessage(
              message.kind === "trialStarted"
                ? "trialStartedTitle"
                : "profileCompleteTitle",
            )}
          </AlertTitle>
          {message.kind === "trialStarted" && (
            <AlertDescription>
              {translateMessage("trialEndText", {
                date: formatTimeStampAsGermanDate(message.trialEnd),
              })}
            </AlertDescription>
          )}
          {message.kind === "noPlan" && (
            <AlertDescription>
              {translateMessage("noPlanText")}{" "}
              <Link href={subscriptionPath} className={linkClassName}>
                {translateMessage("subscriptionLink")}
              </Link>
            </AlertDescription>
          )}
        </Alert>
      )}
    </div>
  );
}

/**
 * The message after the profile completion, or nothing on every other visit
 * of the home page.
 *
 * @returns The message region, or null without a mark.
 */
export function ProfileCompletedMessage() {
  const queryClient = useQueryClient();
  const [isShown, setIsShown] = useState(() =>
    hasProfileCompletionMark(queryClient),
  );
  const hideTimer = useRef<ReturnType<typeof setTimeout>>(undefined);

  // The mark is used up as soon as the message is on the page. Next.js keeps
  // a page that the user left with its state, so the message is hidden then.
  // The timer lets React Strict Mode run this effect twice: the second run
  // stops the hiding.
  useEffect(() => {
    clearTimeout(hideTimer.current);
    removeProfileCompletionMark(queryClient);
    return () => {
      hideTimer.current = setTimeout(() => {
        setIsShown(false);
      }, 0);
    };
  }, [queryClient]);

  return isShown ? <MessageRegion /> : null;
}
