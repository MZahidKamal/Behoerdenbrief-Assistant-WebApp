"use client";

/**
 * The settings card at the top of the admin source page (SCREENS S-18; PRD
 * AD-03): after how many days a web page is read again. It has its own
 * loading and error state, so it never takes the source list away.
 */
import { useTranslations } from "next-intl";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LoadingText } from "@/components/ui/LoadingText";
import { useApplicationSettings } from "@/features/admin/hooks/useApplicationSettings";
import { useKnowledgeSourceErrorText } from "@/features/admin/hooks/useKnowledgeSourceFormErrors";
import { useRecrawlIntervalForm } from "@/features/admin/hooks/useRecrawlIntervalForm";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";
import { retryAndMoveFocus } from "@/lib/retry-focus";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

const cardTitleId = "recrawl-interval-title";
const retryButtonId = "recrawl-interval-retry";
const fieldId = "recrawl-interval-days";
const fieldErrorId = `${fieldId}-error`;
const fieldHintId = `${fieldId}-hint`;

/** The form with its one field; it shows only when the number is known. */
function RecrawlIntervalForm({
  savedIntervalDays,
}: {
  /** The number of days that the server has. */
  savedIntervalDays: number;
}) {
  const translateSources = useTranslations("adminKnowledgeSources");
  const getErrorText = useKnowledgeSourceErrorText();
  const { errorSummaryRef, ...form } =
    useRecrawlIntervalForm(savedIntervalDays);
  const saveErrorText = getErrorText(form.saveError);
  const fieldErrorText = form.hasFieldError
    ? translateSources("intervalErrorText")
    : undefined;

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void form.saveInterval();
      }}
      className="flex min-w-0 flex-col gap-4"
    >
      {/* It can take the focus, but not by Tab (UI_DESIGN §11). */}
      {form.isErrorSummaryShown && (
        <ErrorSummary
          ref={errorSummaryRef}
          title={translateSources("errorSummaryTitle")}
          items={[
            {
              targetId: fieldId,
              text: translateSources("errorSummaryItem", {
                fieldLabel: translateSources("intervalLabel"),
                errorText: translateSources("intervalErrorText"),
              }),
            },
          ]}
        />
      )}
      {saveErrorText !== null && (
        <Alert variant="error">
          <AlertTitle>{translateSources("intervalSaveErrorTitle")}</AlertTitle>
          <AlertDescription>{saveErrorText}</AlertDescription>
        </Alert>
      )}

      <Field>
        <Label htmlFor={fieldId}>{translateSources("intervalLabel")}</Label>
        {/* A text field: a number field gives an empty text for "1e" and
            takes "1e2", so the typed text could not be checked. */}
        <Input
          id={fieldId}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          className="md:max-w-40"
          value={form.intervalText}
          aria-invalid={form.hasFieldError || undefined}
          aria-describedby={joinDescriptionIds([
            form.hasFieldError && fieldErrorId,
            fieldHintId,
          ])}
          onChange={(event) => {
            form.changeIntervalText(event.target.value);
          }}
          onBlur={form.checkField}
        />
        <FieldMessages
          errorId={fieldErrorId}
          errorText={fieldErrorText}
          hintId={fieldHintId}
          hintText={translateSources("intervalHint")}
        />
      </Field>

      <Button
        type="submit"
        variant="outline"
        className="self-start"
        isLoading={form.isSaving}
        onMouseDown={keepFieldFocusOnMouseDown}
      >
        {translateSources("saveButton")}
      </Button>

      {/* How the last save ended; screen readers read it out. */}
      <p role="status" className="text-body text-foreground">
        {form.saveResult === "saved" &&
          translateSources("intervalSavedText", {
            dayCount: savedIntervalDays,
          })}
        {form.saveResult === "unchanged" && translateSources("noChangesText")}
      </p>
    </form>
  );
}

/**
 * The settings card with its loading and error state.
 *
 * @returns The card.
 */
export function RecrawlIntervalCard() {
  const translateSources = useTranslations("adminKnowledgeSources");
  const getErrorText = useKnowledgeSourceErrorText();
  const query = useApplicationSettings();
  const { error, isRequestRunning, errorCount } = useQueryErrorWithRetry(query);
  const loadErrorText = getErrorText(error);
  const savedIntervalDays = query.data?.recrawl_interval_days;

  return (
    <section aria-labelledby={cardTitleId}>
      <Card>
        <CardContent className="flex min-w-0 flex-col gap-4">
          <h2
            id={cardTitleId}
            tabIndex={-1}
            className="text-h3 text-foreground"
          >
            {translateSources("intervalTitle")}
          </h2>

          {/* A failed reload keeps the known number below the error. */}
          {loadErrorText !== null && (
            <div className="flex flex-col items-start gap-4">
              <Alert key={errorCount} variant="error">
                <AlertTitle>
                  {translateSources("intervalLoadErrorTitle")}
                </AlertTitle>
                <AlertDescription>{loadErrorText}</AlertDescription>
              </Alert>
              <Button
                id={retryButtonId}
                type="button"
                variant="outline"
                isLoading={isRequestRunning}
                focusableWhenDisabled
                onClick={() =>
                  void retryAndMoveFocus(
                    query.refetch,
                    retryButtonId,
                    cardTitleId,
                  )
                }
              >
                {translateSources("retryButton")}
              </Button>
            </div>
          )}

          {savedIntervalDays === undefined && loadErrorText === null && (
            <LoadingText text={translateSources("intervalLoadingText")} />
          )}

          {savedIntervalDays !== undefined && (
            <RecrawlIntervalForm savedIntervalDays={savedIntervalDays} />
          )}
        </CardContent>
      </Card>
    </section>
  );
}
