"use client";

/**
 * The part of the upload page that sends the letter (SCREENS S-10; PRD B-07,
 * B-09): the button, the progress and every message about the result. A
 * basic part (SCREENS §2.4).
 */
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useId, useRef } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, linkClassName } from "@/components/ui/button";
import { ProgressBar } from "@/components/ui/ProgressBar";
import { subscriptionPath } from "@/features/billing/subscription-types";
import {
  letterSendButtonId,
  useLetterSending,
} from "@/features/letters/hooks/useLetterSending";
import {
  pictureDrawingFailedCode,
  type LetterUploadProblem,
  type LetterUploadState,
} from "@/features/letters/letter-upload-store";
import { ApiError, useApiErrorText } from "@/lib/api";

// These errors go away only with another plan (PRD B-07, B-09).
const errorCodesWithPlanLink = [
  "transaction_limit_reached",
  "account_read_only",
];

/**
 * Give a function that finds the text for an error of the upload.
 *
 * @returns The function; it takes any error.
 */
export function useLetterErrorText(): (error: unknown) => string {
  const translateUpload = useTranslations("letterUpload");
  const getApiErrorText = useApiErrorText();
  return (error) => {
    const errorCode = error instanceof ApiError ? error.code : null;
    // This error comes from the browser, so the texts of the API lack it.
    if (errorCode === pictureDrawingFailedCode) {
      return translateUpload("pictureDrawingFailedText");
    }
    // Here this code also means that another upload is not done yet
    // (API_DESIGN §4.5).
    return errorCode === "rate_limited"
      ? translateUpload("uploadRunningText")
      : getApiErrorText(error);
  };
}

/** Why the letter was not sent, and what the user can do. */
function ProblemAlert({
  problem,
  wrongFileNumber,
}: {
  problem: LetterUploadProblem;
  /** The place of the wrong file; null when it is not one file. */
  wrongFileNumber: number | null;
}) {
  const translateUpload = useTranslations("letterUpload");
  const getLetterErrorText = useLetterErrorText();
  if (problem.kind === "notArrived") {
    return (
      <Alert variant="error">
        <AlertTitle>{translateUpload("notArrivedTitle")}</AlertTitle>
        <AlertDescription>{translateUpload("notArrivedText")}</AlertDescription>
      </Alert>
    );
  }

  const errorCode =
    problem.error instanceof ApiError ? problem.error.code : null;
  return (
    <Alert variant="error">
      <AlertTitle>
        {translateUpload(
          errorCode === "transaction_limit_reached"
            ? "limitTitle"
            : "problemTitle",
        )}
      </AlertTitle>
      <AlertDescription>
        {wrongFileNumber !== null && (
          <>
            {translateUpload("fileNumberText", { number: wrongFileNumber })}:{" "}
          </>
        )}
        {getLetterErrorText(problem.error)}
        {errorCode !== null && errorCodesWithPlanLink.includes(errorCode) && (
          <>
            {" "}
            <Link href={subscriptionPath} className={linkClassName}>
              {translateUpload("subscriptionLink")}
            </Link>
          </>
        )}
      </AlertDescription>
    </Alert>
  );
}

/** The message when nobody knows the result; the user can look again. */
function ArrivalUnknownAlert({ onCheckAgain }: { onCheckAgain: () => void }) {
  const translateUpload = useTranslations("letterUpload");
  const checkButtonRef = useRef<HTMLButtonElement>(null);

  // The send button is off now, so the focus goes to the only way on.
  useEffect(() => {
    checkButtonRef.current?.focus();
  }, []);

  return (
    <Alert variant="error">
      <AlertTitle>{translateUpload("arrivalUnknownTitle")}</AlertTitle>
      <AlertDescription>
        {translateUpload("arrivalUnknownText")}
      </AlertDescription>
      <div className="col-start-2 pt-[7px]">
        <Button
          ref={checkButtonRef}
          type="button"
          variant="secondary"
          size="sm"
          onClick={onCheckAgain}
        >
          {translateUpload("checkAgainButton")}
        </Button>
      </div>
    </Alert>
  );
}

/** Props of {@link LetterSendPanel}. */
export type LetterSendPanelProps = {
  /** The state of the new letter. */
  uploadState: LetterUploadState;
  /** True when the account cannot add letters. */
  isReadOnly: boolean;
};

/**
 * The send button with the progress and the messages.
 *
 * @param props - See {@link LetterSendPanelProps}.
 * @returns The panel elements.
 */
export function LetterSendPanel({
  uploadState,
  isReadOnly,
}: LetterSendPanelProps) {
  const translateUpload = useTranslations("letterUpload");
  const progressTextId = useId();
  const { sendLetter, stopSending, checkArrivalAgain } = useLetterSending();
  const { entries, phase, problem, problemCount, sentPercent } = uploadState;

  const wrongFileIndex =
    problem?.kind === "error"
      ? entries.findIndex(({ id }) => id === problem.entryId)
      : -1;
  // A text for each running step; the other steps have their own messages.
  const runningStepText = {
    editing: null,
    preparing: translateUpload("preparingStatus"),
    sending: translateUpload("sendingStatus"),
    waitingForAnswer: translateUpload("waitingStatus"),
    checkingArrival: translateUpload(
      uploadState.isStoppedByUser ? "checkingAfterStopStatus" : "checkingStatus",
    ),
    arrivalUnknown: null,
    arrived: null,
  }[phase];

  return (
    <div className="flex flex-col gap-4">
      {/* A new element for each problem, so a screen reader also reads the
          same problem a second time. */}
      {problem !== null && (
        <ProblemAlert
          key={problemCount}
          problem={problem}
          wrongFileNumber={wrongFileIndex < 0 ? null : wrongFileIndex + 1}
        />
      )}
      {phase === "arrivalUnknown" && (
        <ArrivalUnknownAlert onCheckAgain={checkArrivalAgain} />
      )}

      {/* Always there and first empty; a screen reader reads a text that
          comes into it later. */}
      <p
        role="status"
        data-slot="letter-send-status"
        className="text-body text-foreground"
      >
        {runningStepText}
      </p>
      {phase === "sending" && (
        <div className="flex flex-col gap-2">
          <p id={progressTextId} className="text-small text-muted-foreground">
            {translateUpload("sentPercentText", { percent: sentPercent })}
          </p>
          <ProgressBar filledPercent={sentPercent} labelId={progressTextId} />
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        <Button
          id={letterSendButtonId}
          type="button"
          isLoading={runningStepText !== null}
          disabled={
            isReadOnly ||
            entries.length === 0 ||
            uploadState.isReadingFiles ||
            phase === "arrivalUnknown"
          }
          onClick={sendLetter}
        >
          {translateUpload("sendButton")}
        </Button>
        {phase === "sending" && (
          <Button type="button" variant="outline" onClick={stopSending}>
            {translateUpload("stopButton")}
          </Button>
        )}
      </div>
    </div>
  );
}
