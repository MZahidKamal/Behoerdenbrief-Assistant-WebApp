"use client";

/**
 * The content of the upload page (SCREENS S-10; PRD U-01 to U-09, B-09): the
 * info line, the part to add files, the list with the send button, and tips.
 * A basic page (SCREENS §2.4): the logic is in the store and the hooks of
 * this feature.
 */
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Card, CardContent } from "@/components/ui/card";
import { LetterArrivedCard } from "@/features/letters/components/LetterArrivedCard";
import { LetterFileList } from "@/features/letters/components/LetterFileList";
import { LetterFilePicker } from "@/features/letters/components/LetterFilePicker";
import {
  LetterSendPanel,
  useLetterErrorText,
} from "@/features/letters/components/LetterSendPanel";
import {
  letterFileListTitleId,
  useLetterFileList,
  useLetterUploadState,
} from "@/features/letters/hooks/useLetterFileList";
import {
  letterAddTitleId,
  useLetterSending,
} from "@/features/letters/hooks/useLetterSending";
import {
  maximumLetterFiles,
  type LetterFileRefusalReason,
} from "@/features/letters/letter-upload-store";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";

const refusalTextKeys = {
  empty: "refusedEmpty",
  tooLarge: "refusedTooLarge",
  tooManyFiles: "refusedTooManyFiles",
  unreadable: "refusedUnreadable",
  unsupportedType: "refusedUnsupportedType",
} as const satisfies Record<LetterFileRefusalReason, string>;

const tipTextKeys = ["tipFlat", "tipBright", "tipWholePage"] as const;

/** One card of the page with its title; the title can take the focus. */
function UploadSection({
  titleId,
  title,
  children,
}: {
  titleId: string;
  title: string;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={titleId} className="min-w-0">
      <Card variant="glass">
        <CardContent className="flex flex-col gap-5">
          <h2
            id={titleId}
            tabIndex={-1}
            className="text-h2 wrap-break-word text-foreground"
          >
            {title}
          </h2>
          {children}
        </CardContent>
      </Card>
    </section>
  );
}

/**
 * The upload page without its title.
 *
 * @returns The content elements.
 */
export function LetterUploadView() {
  const translateUpload = useTranslations("letterUpload");
  const getLetterErrorText = useLetterErrorText();
  const uploadState = useLetterUploadState();
  const {
    entries,
    refusedFiles,
    refusedReplacement,
    choiceCount,
    phase,
    problem,
  } = uploadState;
  const { lastChange, addFiles, ...fileListActions } = useLetterFileList();
  const { startNextLetter } = useLetterSending();
  // The banner of the user area shows the reason and the link to the plans.
  const isReadOnly = useOwnAccount(false).data?.is_read_only === true;
  const isLocked = phase !== "editing";

  if (uploadState.arrivedTransactionNumber !== null) {
    return (
      <LetterArrivedCard
        transactionNumber={uploadState.arrivedTransactionNumber}
        onStartNextLetter={startNextLetter}
      />
    );
  }

  return (
    <>
      <Alert variant="info">
        <AlertTitle>{translateUpload("infoTitle")}</AlertTitle>
        <AlertDescription>{translateUpload("infoText")}</AlertDescription>
      </Alert>

      <div className="grid items-start gap-4 lg:grid-cols-2">
        <UploadSection
          titleId={letterAddTitleId}
          title={translateUpload("addTitle")}
        >
          <LetterFilePicker
            isDisabled={isReadOnly || isLocked}
            onFilesChosen={(files) => void addFiles(files)}
          />
          {/* A new element for each choice, so the same message is read out
              a second time. */}
          {refusedFiles.length > 0 && (
            <Alert key={choiceCount} variant="error">
              <AlertTitle>{translateUpload("refusedTitle")}</AlertTitle>
              <AlertDescription>
                <ul role="list" className="flex flex-col gap-1">
                  {refusedFiles.map(({ fileName, reason }, index) => (
                    <li key={index} className="wrap-anywhere">
                      <bdi>{fileName}</bdi>:{" "}
                      {translateUpload(refusalTextKeys[reason])}
                    </li>
                  ))}
                </ul>
              </AlertDescription>
            </Alert>
          )}
        </UploadSection>

        <UploadSection
          titleId={letterFileListTitleId}
          title={translateUpload("listTitle", {
            count: entries.length,
            limit: maximumLetterFiles,
          })}
        >
          {entries.length === 0 ? (
            <p className="text-body text-muted-foreground">
              {translateUpload("emptyListText")}
            </p>
          ) : (
            <LetterFileList
              entries={entries}
              isLocked={isLocked}
              wrongFile={
                problem?.kind === "error" && problem.entryId !== null
                  ? {
                      entryId: problem.entryId,
                      errorText: getLetterErrorText(problem.error),
                    }
                  : null
              }
              isReplacingOff={isReadOnly}
              refusedReplacement={
                refusedReplacement === null
                  ? null
                  : {
                      entryId: refusedReplacement.entryId,
                      text: `${translateUpload("replaceRefusedText")} ${translateUpload(refusalTextKeys[refusedReplacement.reason])}`,
                      count: choiceCount,
                    }
              }
              actions={fileListActions}
            />
          )}
          <LetterSendPanel uploadState={uploadState} isReadOnly={isReadOnly} />
        </UploadSection>
      </div>

      <UploadSection
        titleId="letter-tips-title"
        title={translateUpload("tipsTitle")}
      >
        <ul className="flex list-disc flex-col gap-2 pl-5 text-body text-foreground">
          {tipTextKeys.map((tipTextKey) => (
            <li key={tipTextKey}>{translateUpload(tipTextKey)}</li>
          ))}
        </ul>
      </UploadSection>

      {/* Always there and first empty; a screen reader reads a text that
          comes into it later. */}
      <div role="status" data-slot="letter-list-status" className="sr-only">
        {lastChange !== null && (
          <p key={lastChange.changeNumber}>
            {translateUpload(lastChange.textKey, {
              count: lastChange.count,
              number: lastChange.number,
              total: lastChange.total,
            })}
          </p>
        )}
      </div>
    </>
  );
}
