"use client";

/**
 * The letters of one page of the history (SCREENS S-11; PRD H-01, E-07): one
 * card for each letter. A list of cards needs no sideways scroll on a phone
 * (DESIGN_HANDOFF §5).
 */
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Badge, type BadgeVariant } from "@/components/ui/Badge";
import { Card, CardContent } from "@/components/ui/card";
import { DeadlineBadge } from "@/features/letters/components/DeadlineBadge";
import type { LetterListItem } from "@/features/letters/letter-history";
import { formatTimeStampAsGermanDate } from "@/lib/german-date";

type LetterStatus = LetterListItem["processing_status"];

const statusBadgeVariants = {
  queued: "info",
  processing: "inProgress",
  ready: "success",
  failed: "destructive",
} as const satisfies Record<LetterStatus, BadgeVariant>;

const statusTextKeys = {
  queued: "statusQueued",
  processing: "statusProcessing",
  ready: "statusReady",
  failed: "statusFailed",
} as const satisfies Record<LetterStatus, string>;

/** One label with its value in a letter card. */
function LetterDetail({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-small text-muted-foreground">{label}</dt>
      <dd className="flex flex-wrap gap-2 text-body wrap-anywhere text-foreground">
        {children}
      </dd>
    </div>
  );
}

/** One letter with all that the history knows about it. */
function LetterCard({ letter }: { letter: LetterListItem }) {
  const translateHistory = useTranslations("letterHistory");
  const {
    authority,
    processing_status: status,
    effective_deadline: deadline,
    latest_version_number: versionNumber,
    is_sent: isSent,
  } = letter;
  const isReplyOpen =
    letter.reply_needed === true && versionNumber === null && !isSent;

  return (
    <Card>
      <CardContent className="flex min-w-0 flex-col gap-4">
        {authority === null ? (
          <h3 className="text-h3 wrap-anywhere text-foreground">
            {translateHistory(
              status === "failed" ? "authorityUnknown" : "authorityPending",
            )}
          </h3>
        ) : (
          <h3 lang="de" className="text-h3 wrap-anywhere text-foreground">
            {authority.display_name}
          </h3>
        )}

        <dl className="grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2">
          <LetterDetail label={translateHistory("statusLabel")}>
            <Badge variant={statusBadgeVariants[status]}>
              {translateHistory(statusTextKeys[status])}
            </Badge>
          </LetterDetail>
          {deadline !== null && (
            <LetterDetail label={translateHistory("deadlineLabel")}>
              <DeadlineBadge deadline={deadline} />
            </LetterDetail>
          )}
          {/* Without a reply and without a need for one, nothing shows. */}
          {(versionNumber !== null || isSent || isReplyOpen) && (
            <LetterDetail label={translateHistory("replyLabel")}>
              {versionNumber !== null && (
                <Badge variant="neutral">
                  {translateHistory("versionText", { number: versionNumber })}
                </Badge>
              )}
              {isSent && (
                <Badge variant="success">{translateHistory("sentText")}</Badge>
              )}
              {isReplyOpen && (
                <Badge variant="info">
                  {translateHistory("replyNeededText")}
                </Badge>
              )}
            </LetterDetail>
          )}
          <LetterDetail label={translateHistory("uploadedLabel")}>
            {formatTimeStampAsGermanDate(letter.created_at)}
          </LetterDetail>
          <LetterDetail label={translateHistory("numberLabel")}>
            {letter.transaction_number}
          </LetterDetail>
        </dl>
      </CardContent>
    </Card>
  );
}

/** The props of {@link LetterHistoryList}. */
type LetterHistoryListProps = {
  /** The letters of this page, newest first. */
  letters: readonly LetterListItem[];
  /** The id of the title of the list. */
  titleId: string;
  /** True while another page loads and the old one still shows. */
  isBusy: boolean;
};

/**
 * The list of letter cards. It is no live region, so a poll stays silent.
 *
 * @param props - See {@link LetterHistoryListProps}.
 * @returns The list element.
 */
export function LetterHistoryList({
  letters,
  titleId,
  isBusy,
}: LetterHistoryListProps) {
  return (
    <ul
      role="list"
      aria-labelledby={titleId}
      aria-busy={isBusy || undefined}
      className="flex flex-col gap-4"
    >
      {letters.map((letter) => (
        <li key={letter.id}>
          <LetterCard letter={letter} />
        </li>
      ))}
    </ul>
  );
}
