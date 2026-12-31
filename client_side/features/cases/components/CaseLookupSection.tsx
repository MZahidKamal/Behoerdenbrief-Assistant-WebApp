"use client";

/**
 * The case lookup of the home page (SCREENS S-09; PRD C-03; MEMORY D-357):
 * choose an authority, then a case, and see its panel. A user without any
 * case does not see it. Its error stays inside its card, so the rest of the
 * page works without it.
 */
import { useTranslations } from "next-intl";
import { useId, type ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { CaseDetailPanel } from "@/features/cases/components/CaseDetailPanel";
import { useCaseLookup } from "@/features/cases/hooks/useCaseLookup";
import { useKeptFocus } from "@/features/cases/hooks/useKeptFocus";
import { useApiErrorText } from "@/lib/api";
import {
  isAccountDeletedError,
  isEndedSessionError,
  isSecondFactorMissingError,
} from "@/lib/session-end";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

const sectionTitleId = "case-lookup-title";

/** Mark the German words of a text for screen readers. */
const markGerman = (chunks: ReactNode) => <span lang="de">{chunks}</span>;

/** Props of {@link CaseLookupSection}. */
export type CaseLookupSectionProps = {
  /** The id of the page title; it takes the focus when the section goes. */
  pageTitleId: string;
};

/**
 * The section with the two choices and the panel of the chosen case.
 *
 * @param props - See {@link CaseLookupSectionProps}.
 * @returns The section, or nothing without a case and while the list loads.
 */
export function CaseLookupSection({ pageTitleId }: CaseLookupSectionProps) {
  const translateCases = useTranslations("caseLookup");
  const getApiErrorText = useApiErrorText();
  const authoritySelectId = useId();
  const caseSelectId = useId();
  const {
    caseListQuery,
    authorities,
    authorityCases,
    caseSummary,
    caseDetailQuery,
    hasUserChosen,
    isGoneMessageShown,
    chooseAuthority,
    chooseCase,
  } = useCaseLookup();
  // While the request runs again, the last error stays, so the button stays
  // in the page and keeps the focus.
  const { error, isRequestRunning, errorCount, retry } =
    useQueryErrorWithRetry(caseListQuery);
  const keptFocusHandlers = useKeptFocus([sectionTitleId, pageTitleId]);

  // After an ended session, a deleted account or a missing 2FA step,
  // ExpiredSessionHandler leads the user away. A user who is known to have
  // no case gets no error about cases.
  const isErrorShown =
    error !== null &&
    !isEndedSessionError(error) &&
    !isAccountDeletedError(error) &&
    !isSecondFactorMissingError(error) &&
    (caseListQuery.data === undefined || authorities.length > 0);

  // The message about the last case that is gone needs its section.
  if (!isErrorShown && authorities.length === 0 && !isGoneMessageShown) {
    return null;
  }

  // A page that opens with a panel says nothing by itself.
  const isPanelAnnounced =
    hasUserChosen &&
    caseSummary !== null &&
    caseDetailQuery.data !== undefined;

  return (
    <section
      data-slot="case-lookup"
      aria-labelledby={sectionTitleId}
      className="min-w-0"
      {...keptFocusHandlers}
    >
      <Card variant="glass">
        <CardContent className="flex min-w-0 flex-col gap-6">
          <div className="min-w-0">
            <h2
              id={sectionTitleId}
              tabIndex={-1}
              className="text-h2 wrap-break-word text-foreground"
            >
              {translateCases.rich("title", { german: markGerman })}
            </h2>
            {/* Always in the section, so a screen reader reads a message
                that comes in later. */}
            <div role="status">
              {isGoneMessageShown && (
                <Alert variant="info" className="mt-4">
                  <AlertTitle>{translateCases("goneTitle")}</AlertTitle>
                  <AlertDescription>
                    {translateCases("goneText")}
                  </AlertDescription>
                </Alert>
              )}
            </div>
          </div>

          {isErrorShown && (
            <div className="flex flex-col items-start gap-4">
              {/* A new element for each error, so a screen reader also reads
                  the same error a second time. */}
              <Alert key={errorCount} variant="error">
                <AlertTitle>{translateCases("loadErrorTitle")}</AlertTitle>
                <AlertDescription>{getApiErrorText(error)}</AlertDescription>
              </Alert>
              <Button
                type="button"
                variant="outline"
                isLoading={isRequestRunning}
                onClick={retry}
              >
                {translateCases("retryButton")}
              </Button>
            </div>
          )}

          {authorities.length > 0 && (
            <>
              <p className="text-body text-muted-foreground">
                {translateCases("introText")}
              </p>
              <div className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-2">
                <Field>
                  <Label htmlFor={authoritySelectId}>
                    {translateCases("authorityLabel")}
                  </Label>
                  <NativeSelect
                    id={authoritySelectId}
                    value={authorityCases?.authority.id ?? ""}
                    onChange={(event) => {
                      chooseAuthority(event.target.value || null);
                    }}
                  >
                    {authorities.length > 1 && (
                      <option value="">
                        {translateCases("authorityPlaceholder")}
                      </option>
                    )}
                    {authorities.map(({ authority }) => (
                      <option key={authority.id} value={authority.id} lang="de">
                        {authority.display_name}
                      </option>
                    ))}
                  </NativeSelect>
                </Field>
                {authorityCases !== null && (
                  <Field>
                    <Label htmlFor={caseSelectId}>
                      <span>
                        {translateCases.rich("caseLabel", {
                          german: markGerman,
                        })}
                      </span>
                    </Label>
                    <NativeSelect
                      id={caseSelectId}
                      value={caseSummary?.id ?? ""}
                      onChange={(event) => {
                        chooseCase(event.target.value || null);
                      }}
                    >
                      {authorityCases.cases.length > 1 && (
                        <option value="">
                          {translateCases("casePlaceholder")}
                        </option>
                      )}
                      {authorityCases.cases.map(
                        ({ id, case_reference: { label, value } }) => (
                          <option key={id} value={id} lang="de">
                            {`${label}: ${value}`}
                          </option>
                        ),
                      )}
                    </NativeSelect>
                  </Field>
                )}
              </div>
            </>
          )}

          <p role="status" className="sr-only">
            {isPanelAnnounced &&
              translateCases.rich("panelLoadedStatus", {
                german: markGerman,
                case: `${caseSummary.case_reference.label}: ${caseSummary.case_reference.value}`,
              })}
          </p>

          {caseSummary !== null && (
            <CaseDetailPanel
              key={caseSummary.id}
              caseSummary={caseSummary}
              caseDetailQuery={caseDetailQuery}
            />
          )}
        </CardContent>
      </Card>
    </section>
  );
}
