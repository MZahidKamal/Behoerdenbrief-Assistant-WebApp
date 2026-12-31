"use client";

/**
 * The panel of one case (SCREENS S-09; PRD C-02, C-03): the current contact,
 * the current numbers, the letter of each, and the older details. Every value
 * comes from a letter or from the user and shows as text only.
 */
import type { UseQueryResult } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId, useState, type ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/Badge";
import { Button, linkClassName } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import { splitCaseHistory } from "@/features/cases/case-choice";
import {
  getEmailLinkAddress,
  getPhoneLinkAddress,
} from "@/features/cases/case-contact-links";
import type {
  CaseContact,
  CaseDetail,
  CaseNumber,
  CaseSummary,
} from "@/features/cases/case-types";
import { useApiErrorText } from "@/lib/api";
import { cn } from "@/lib/class-name-merge";
import { formatIsoDateAsGermanDate } from "@/lib/german-date";
import { retryAndMoveFocus } from "@/lib/retry-focus";
import {
  isAccountDeletedError,
  isEndedSessionError,
  isSecondFactorMissingError,
} from "@/lib/session-end";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

const partTitleClassName = "text-body font-medium text-foreground";
const detailListClassName = "grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2";

/** The letter that a value comes from. A text, until T-242 has its page. */
function SourceLetter({ letterDate }: { letterDate: string | null }) {
  const translateCases = useTranslations("caseLookup");
  return (
    <span className="block text-small text-muted-foreground">
      {letterDate === null
        ? translateCases("sourceWithoutDateText")
        : translateCases("sourceText", {
            date: formatIsoDateAsGermanDate(letterDate),
          })}
    </span>
  );
}

/** One label of the app with its German value. */
function ContactValue({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-small text-muted-foreground">{label}</dt>
      <dd
        lang="de"
        className="text-body wrap-anywhere whitespace-pre-line text-foreground"
      >
        {children}
      </dd>
    </div>
  );
}

/** A value as a link, or as a text when it has no safe address. */
function ContactLink({
  text,
  linkAddress,
}: {
  text: string;
  linkAddress: string | null;
}) {
  if (linkAddress === null) {
    return text;
  }
  return (
    <a href={linkAddress} className={cn(linkClassName, "tap-target")}>
      {text}
    </a>
  );
}

/** The values of one contact that exist, and their letter. */
function ContactDetails({ contact }: { contact: CaseContact }) {
  const translateCases = useTranslations("caseLookup");
  const { department, officer_name: officerName, phone, email, address } =
    contact;
  return (
    <div className="flex w-full min-w-0 flex-col gap-3">
      <dl className={detailListClassName}>
        {department !== null && (
          <ContactValue label={translateCases("departmentLabel")}>
            {department}
          </ContactValue>
        )}
        {officerName !== null && (
          <ContactValue label={translateCases("officerLabel")}>
            {officerName}
          </ContactValue>
        )}
        {phone !== null && (
          <ContactValue label={translateCases("phoneLabel")}>
            <ContactLink text={phone} linkAddress={getPhoneLinkAddress(phone)} />
          </ContactValue>
        )}
        {email !== null && (
          <ContactValue label={translateCases("emailLabel")}>
            <ContactLink text={email} linkAddress={getEmailLinkAddress(email)} />
          </ContactValue>
        )}
        {address !== null && (
          <ContactValue label={translateCases("addressLabel")}>
            {address}
          </ContactValue>
        )}
      </dl>
      <p>
        <SourceLetter letterDate={contact.source_letter_date} />
      </p>
    </div>
  );
}

/** Numbers with their German labels, each with its letter. */
function NumberList({
  numbers,
  areOlder = false,
}: {
  numbers: readonly CaseNumber[];
  areOlder?: boolean;
}) {
  const translateCases = useTranslations("caseLookup");
  return (
    <dl className={detailListClassName}>
      {/* The list never changes its order, so the index is a safe key. */}
      {numbers.map((number, index) => (
        <div key={index} className="min-w-0">
          <dt
            lang="de"
            className="text-small wrap-anywhere text-muted-foreground"
          >
            {number.label}
          </dt>
          <dd className="text-body wrap-anywhere text-foreground">
            <span lang="de" className="block">
              {number.value}
            </span>
            {areOlder && (
              <Badge variant="neutral">{translateCases("olderBadge")}</Badge>
            )}
            <SourceLetter letterDate={number.source_letter_date} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** The contacts and the numbers of the older letters, closed at first. */
function OlderDetails({
  contacts,
  numbers,
}: {
  contacts: readonly CaseContact[];
  numbers: readonly CaseNumber[];
}) {
  const translateCases = useTranslations("caseLookup");
  const [areDetailsOpen, setAreDetailsOpen] = useState(false);
  const detailsId = useId();
  return (
    <div className="flex min-w-0 flex-col items-start gap-4">
      <Button
        type="button"
        variant="outline"
        aria-expanded={areDetailsOpen}
        aria-controls={detailsId}
        onClick={() => {
          setAreDetailsOpen((wereOpen) => !wereOpen);
        }}
      >
        {translateCases("olderButton")}
      </Button>
      <div id={detailsId} hidden={!areDetailsOpen} className="w-full min-w-0">
        {areDetailsOpen && (
          <div className="flex min-w-0 flex-col gap-4">
            <p className="text-body text-muted-foreground">
              {translateCases("olderText")}
            </p>
            {contacts.length > 0 && (
              <>
                <h4 className={partTitleClassName}>
                  {translateCases("olderContactsTitle")}
                </h4>
                <ul role="list" className="flex min-w-0 flex-col gap-4">
                  {contacts.map((contact, index) => (
                    <li
                      key={index}
                      className="flex min-w-0 flex-col items-start gap-2"
                    >
                      <Badge variant="neutral">
                        {translateCases("olderBadge")}
                      </Badge>
                      <ContactDetails contact={contact} />
                    </li>
                  ))}
                </ul>
              </>
            )}
            {numbers.length > 0 && (
              <>
                <h4 className={partTitleClassName}>
                  {translateCases("olderNumbersTitle")}
                </h4>
                <NumberList numbers={numbers} areOlder />
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** The loaded case: what is current, then what is older. */
function CaseHistoryView({ caseDetail }: { caseDetail: CaseDetail }) {
  const translateCases = useTranslations("caseLookup");
  const { currentContact, olderContacts, currentNumbers, olderNumbers } =
    splitCaseHistory(caseDetail);
  return (
    <>
      <h4 className={partTitleClassName}>
        {translateCases("currentContactTitle")}
      </h4>
      {currentContact === null ? (
        <p className="text-body text-foreground">
          {translateCases("noContactText")}
        </p>
      ) : (
        <ContactDetails contact={currentContact} />
      )}
      {currentNumbers.length > 0 && (
        <>
          <h4 className={partTitleClassName}>
            {translateCases("currentNumbersTitle")}
          </h4>
          <NumberList numbers={currentNumbers} />
        </>
      )}
      {(olderContacts.length > 0 || olderNumbers.length > 0) && (
        <OlderDetails contacts={olderContacts} numbers={olderNumbers} />
      )}
    </>
  );
}

/** Props of {@link CaseDetailPanel}. */
export type CaseDetailPanelProps = {
  /** The chosen case; its label and its number are the title. */
  caseSummary: CaseSummary;
  /** The query of this case, from `useCaseDetail`. */
  caseDetailQuery: UseQueryResult<CaseDetail>;
};

/**
 * The panel of one case with its own loading text and its own error. Give it
 * the id of the case as its key, so nothing of another case stays in it. A
 * failed reload keeps the last content below the error.
 *
 * @param props - See {@link CaseDetailPanelProps}.
 * @returns The panel element.
 */
export function CaseDetailPanel({
  caseSummary,
  caseDetailQuery,
}: CaseDetailPanelProps) {
  const translateCases = useTranslations("caseLookup");
  const getApiErrorText = useApiErrorText();
  const titleId = useId();
  const retryButtonId = useId();
  // While the request runs again, the last error stays, so the button stays
  // in the page and keeps the focus.
  const { error, isRequestRunning, errorCount } =
    useQueryErrorWithRetry(caseDetailQuery);
  const { label, value } = caseSummary.case_reference;
  const caseDetail = caseDetailQuery.data;

  // After an ended session, a deleted account or a missing 2FA step,
  // ExpiredSessionHandler leads the user away.
  const isErrorShown =
    error !== null &&
    !isEndedSessionError(error) &&
    !isAccountDeletedError(error) &&
    !isSecondFactorMissingError(error);

  return (
    <section
      aria-labelledby={titleId}
      className="flex min-w-0 flex-col gap-4 border-t border-border pt-6"
    >
      <h3
        id={titleId}
        tabIndex={-1}
        lang="de"
        className="text-h3 wrap-anywhere text-foreground"
      >
        {`${label}: ${value}`}
      </h3>
      {isErrorShown && (
        <div className="flex flex-col items-start gap-4">
          {/* A new element for each error, so a screen reader also reads the
              same error a second time. */}
          <Alert key={errorCount} variant="error">
            <AlertTitle>{translateCases("panelErrorTitle")}</AlertTitle>
            <AlertDescription>{getApiErrorText(error)}</AlertDescription>
          </Alert>
          <Button
            id={retryButtonId}
            type="button"
            variant="outline"
            isLoading={isRequestRunning}
            onClick={() =>
              void retryAndMoveFocus(
                caseDetailQuery.refetch,
                retryButtonId,
                titleId,
              )
            }
          >
            {translateCases("retryButton")}
          </Button>
        </div>
      )}
      {caseDetail !== undefined && <CaseHistoryView caseDetail={caseDetail} />}
      {caseDetail === undefined && !isErrorShown && (
        <LoadingText text={translateCases("panelLoadingText")} />
      )}
    </section>
  );
}
