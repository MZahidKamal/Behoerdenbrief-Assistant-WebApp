"use client";

/**
 * The form that replaces the file of a PDF source (SCREENS S-18; PRD AD-05).
 * It is a form of its own, so each form sends exactly one request and
 * nothing is saved by half (MEMORY D-326).
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";

import { FileInput } from "@/components/ui/file-input";
import {
  changeHintId,
  KnowledgeSourceField,
  KnowledgeSourceFormFrame,
  knowledgeSourceControlIds,
} from "@/features/admin/components/KnowledgeSourceFormFrame";
import { useKnowledgeSourceFormErrors } from "@/features/admin/hooks/useKnowledgeSourceFormErrors";
import type { KnowledgeSourceFormCloseHandler } from "@/features/admin/hooks/useKnowledgeSourceForms";
import { useReplaceKnowledgeSourceFile } from "@/features/admin/hooks/useKnowledgeSourceMutations";
import {
  knowledgeSourceFileFormSchema,
  type KnowledgeSourceFileFormInput,
  type KnowledgeSourceFileFormValues,
} from "@/features/admin/knowledge-source-form-schema";
import type { KnowledgeSource } from "@/features/admin/knowledge-source-types";

/** The props of the file form. */
type KnowledgeSourceFileFormProps = {
  /** The PDF source that gets a new file. */
  source: KnowledgeSource;
  /** Called once when the form is done. */
  onClosed: KnowledgeSourceFormCloseHandler;
};

/**
 * The file form with its check and its one request.
 *
 * @param props - See {@link KnowledgeSourceFileFormProps}.
 * @returns The card with the form.
 */
export function KnowledgeSourceFileForm({
  source,
  onClosed,
}: KnowledgeSourceFileFormProps) {
  const translateSources = useTranslations("adminKnowledgeSources");
  const replaceFile = useReplaceKnowledgeSourceFile();
  const {
    handleSubmit,
    setError,
    trigger,
    control,
    formState: { errors },
  } = useForm<
    KnowledgeSourceFileFormInput,
    unknown,
    KnowledgeSourceFileFormValues
  >({
    resolver: zodResolver(knowledgeSourceFileFormSchema),
    defaultValues: { file: null },
    mode: "onBlur",
    shouldFocusError: false,
  });
  const formErrors = useKnowledgeSourceFormErrors(
    [
      {
        fieldName: "file",
        controlId: knowledgeSourceControlIds.file,
        labelText: translateSources("fileLabel"),
        errorCode: errors.file?.message,
      },
    ],
    replaceFile.error,
    (_fieldName, code) => {
      setError("file", { type: "server", message: code });
    },
  );

  // When the form opens, the focus goes to the file field, once.
  useEffect(() => {
    document.getElementById(knowledgeSourceControlIds.file)?.focus();
  }, []);

  function sendFile({ file }: KnowledgeSourceFileFormValues) {
    replaceFile.mutate(
      { knowledgeSourceId: source.id, file },
      {
        onSuccess: (savedSource) => {
          onClosed("fileReplaced", savedSource.title);
        },
        onError: formErrors.showServerErrors,
      },
    );
  }

  return (
    <KnowledgeSourceFormFrame
      titleText={translateSources("replaceFileTitle")}
      changeHintText={translateSources("replaceFileHint")}
      errorSummaryItems={formErrors.summaryItems}
      errorSummaryRef={formErrors.errorSummaryRef}
      generalErrorText={formErrors.generalErrorText}
      isSaving={replaceFile.isPending}
      onSubmit={handleSubmit(sendFile, formErrors.showErrorSummary)}
      onCancel={() => {
        onClosed("cancelled");
      }}
    >
      {/* Which source gets the new file; it cannot be changed here. */}
      <dl className="min-w-0">
        <dt className="text-small text-muted-foreground">
          {translateSources("titleLabel")}
        </dt>
        <dd lang="de" className="text-body wrap-anywhere text-foreground">
          {source.title}
        </dd>
      </dl>

      <KnowledgeSourceField
        fieldName="file"
        labelText={translateSources("fileLabel")}
        hintText={translateSources("fileHint")}
        errorText={formErrors.getErrorText("file")}
        extraDescriptionId={changeHintId}
      >
        {(controlProps) => (
          // No check on blur: the field loses the focus when the file window
          // opens, before a file is chosen.
          <Controller
            control={control}
            name="file"
            render={({ field }) => (
              <FileInput
                {...controlProps}
                ref={field.ref}
                name={field.name}
                accept="application/pdf,.pdf"
                onChange={(event) => {
                  field.onChange(event.target.files?.[0] ?? null);
                  void trigger("file");
                }}
              />
            )}
          />
        )}
      </KnowledgeSourceField>
    </KnowledgeSourceFormFrame>
  );
}
