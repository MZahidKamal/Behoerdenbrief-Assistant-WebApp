"use client";

/**
 * The form that changes a knowledge source (SCREENS S-18; PRD AD-05): the
 * title, and the address of a web page or the text of a text source. The
 * list never has the text, so a text source is read first.
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect, useRef } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { LoadingText } from "@/components/ui/LoadingText";
import { Textarea } from "@/components/ui/textarea";
import {
  changeHintId,
  KnowledgeSourceField,
  KnowledgeSourceFormFrame,
  knowledgeSourceControlIds,
} from "@/features/admin/components/KnowledgeSourceFormFrame";
import { useKnowledgeSource } from "@/features/admin/hooks/useKnowledgeSource";
import {
  useKnowledgeSourceErrorText,
  useKnowledgeSourceFormErrors,
  type KnowledgeSourceFormField,
} from "@/features/admin/hooks/useKnowledgeSourceFormErrors";
import type { KnowledgeSourceFormCloseHandler } from "@/features/admin/hooks/useKnowledgeSourceForms";
import { useChangeKnowledgeSource } from "@/features/admin/hooks/useKnowledgeSourceMutations";
import {
  buildKnowledgeSourceEditFormValues,
  getChangedKnowledgeSourceFields,
  knowledgeSourceEditFormSchemas,
  type KnowledgeSourceEditFormInput,
  type KnowledgeSourceEditFormValues,
} from "@/features/admin/knowledge-source-form-schema";
import type { KnowledgeSource } from "@/features/admin/knowledge-source-types";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

/** The props of the edit form. */
type KnowledgeSourceEditFormProps = {
  /** The source to change, as the list showed it. */
  source: KnowledgeSource;
  /** Called once when the form is done. */
  onClosed: KnowledgeSourceFormCloseHandler;
};

/**
 * The edit form; for a text source first the loading state or an error.
 *
 * @param props - See {@link KnowledgeSourceEditFormProps}.
 * @returns The card with the form, or with the state of the loading.
 */
export function KnowledgeSourceEditForm({
  source,
  onClosed,
}: KnowledgeSourceEditFormProps) {
  const isTextSource = source.source_type === "text";
  const sourceQuery = useKnowledgeSource(source.id, isTextSource);
  const loadedSource = isTextSource ? sourceQuery.data : source;

  if (loadedSource === undefined) {
    return (
      <SourceLoadingCard
        query={sourceQuery}
        onCancel={() => {
          onClosed("cancelled");
        }}
      />
    );
  }
  return <LoadedSourceForm source={loadedSource} onClosed={onClosed} />;
}

/** The card while a text source loads, or after that failed. */
function SourceLoadingCard({
  query,
  onCancel,
}: {
  query: ReturnType<typeof useKnowledgeSource>;
  onCancel: () => void;
}) {
  const translateSources = useTranslations("adminKnowledgeSources");
  const getErrorText = useKnowledgeSourceErrorText();
  const { error, isRequestRunning, errorCount, retry } =
    useQueryErrorWithRetry(query);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const errorText = getErrorText(error);

  // The button that opened the form is gone, so the title takes the focus
  // until the fields are there.
  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  return (
    <Card>
      <CardContent className="flex min-w-0 flex-col items-start gap-6">
        <h2
          ref={headingRef}
          tabIndex={-1}
          className="text-h2 text-foreground"
        >
          {translateSources("editTitle")}
        </h2>
        {errorText === null ? (
          <LoadingText text={translateSources("loadingSourceText")} />
        ) : (
          <>
            {/* The key makes a screen reader read a repeated error again. */}
            <Alert key={errorCount} variant="error">
              <AlertTitle>{translateSources("sourceErrorTitle")}</AlertTitle>
              <AlertDescription>{errorText}</AlertDescription>
            </Alert>
            <Button
              type="button"
              isLoading={isRequestRunning}
              focusableWhenDisabled
              onClick={retry}
            >
              {translateSources("retryButton")}
            </Button>
          </>
        )}
        <Button type="button" variant="outline" onClick={onCancel}>
          {translateSources("cancelButton")}
        </Button>
      </CardContent>
    </Card>
  );
}

/** The form with the values of the source. */
function LoadedSourceForm({ source, onClosed }: KnowledgeSourceEditFormProps) {
  const translateSources = useTranslations("adminKnowledgeSources");
  const changeSource = useChangeKnowledgeSource();
  const sourceType = source.source_type;
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<
    KnowledgeSourceEditFormInput,
    unknown,
    KnowledgeSourceEditFormValues
  >({
    // The rule depends on the type, which never changes for one source.
    resolver: zodResolver(knowledgeSourceEditFormSchemas[sourceType]),
    defaultValues: buildKnowledgeSourceEditFormValues(source),
    mode: "onBlur",
    shouldFocusError: false,
  });

  const shownFields: KnowledgeSourceFormField[] = [
    {
      fieldName: "title",
      controlId: knowledgeSourceControlIds.title,
      labelText: translateSources("titleLabel"),
      errorCode: errors.title?.message,
    },
  ];
  if (sourceType === "url") {
    shownFields.push({
      fieldName: "sourceUrl",
      controlId: knowledgeSourceControlIds.sourceUrl,
      labelText: translateSources("sourceUrlLabel"),
      errorCode: errors.sourceUrl?.message,
    });
  } else if (sourceType === "text") {
    shownFields.push({
      fieldName: "textContent",
      controlId: knowledgeSourceControlIds.textContent,
      labelText: translateSources("textContentLabel"),
      errorCode: errors.textContent?.message,
    });
  }
  const formErrors = useKnowledgeSourceFormErrors(
    shownFields,
    changeSource.error,
    (fieldName, code) => {
      setError(fieldName as keyof KnowledgeSourceEditFormInput, {
        type: "server",
        message: code,
      });
    },
  );

  // When the form opens, the focus goes to the title field, once.
  useEffect(() => {
    document.getElementById(knowledgeSourceControlIds.title)?.focus();
  }, []);

  // One PATCH with only the changed fields; with no change nothing is sent.
  function sendChanges(formValues: KnowledgeSourceEditFormValues) {
    const changes = getChangedKnowledgeSourceFields(formValues, source);
    if (Object.keys(changes).length === 0) {
      onClosed("unchanged");
      return;
    }
    changeSource.mutate(
      { knowledgeSourceId: source.id, changes },
      {
        onSuccess: (savedSource) => {
          onClosed("saved", savedSource.title);
        },
        onError: formErrors.showServerErrors,
      },
    );
  }

  return (
    <KnowledgeSourceFormFrame
      titleText={translateSources("editTitle")}
      changeHintText={translateSources("changeHint")}
      errorSummaryItems={formErrors.summaryItems}
      errorSummaryRef={formErrors.errorSummaryRef}
      generalErrorText={formErrors.generalErrorText}
      isSaving={changeSource.isPending}
      onSubmit={handleSubmit(sendChanges, formErrors.showErrorSummary)}
      onCancel={() => {
        onClosed("cancelled");
      }}
    >
      {/* The first field also names the hint, so a screen reader reads it
          when the form opens. */}
      <KnowledgeSourceField
        fieldName="title"
        labelText={translateSources("titleLabel")}
        hintText={translateSources("titleHint")}
        errorText={formErrors.getErrorText("title")}
        extraDescriptionId={changeHintId}
      >
        {(controlProps) => (
          <Input
            type="text"
            lang="de"
            autoComplete="off"
            {...controlProps}
            {...register("title")}
          />
        )}
      </KnowledgeSourceField>

      {sourceType === "url" && (
        <KnowledgeSourceField
          fieldName="sourceUrl"
          labelText={translateSources("sourceUrlLabel")}
          hintText={translateSources("sourceUrlHint")}
          errorText={formErrors.getErrorText("sourceUrl")}
        >
          {(controlProps) => (
            <Input
              type="url"
              autoComplete="off"
              {...controlProps}
              {...register("sourceUrl")}
            />
          )}
        </KnowledgeSourceField>
      )}

      {sourceType === "text" && (
        <KnowledgeSourceField
          fieldName="textContent"
          labelText={translateSources("textContentLabel")}
          hintText={translateSources("textContentHint")}
          errorText={formErrors.getErrorText("textContent")}
        >
          {(controlProps) => (
            <Textarea
              lang="de"
              rows={10}
              {...controlProps}
              {...register("textContent")}
            />
          )}
        </KnowledgeSourceField>
      )}
    </KnowledgeSourceFormFrame>
  );
}
