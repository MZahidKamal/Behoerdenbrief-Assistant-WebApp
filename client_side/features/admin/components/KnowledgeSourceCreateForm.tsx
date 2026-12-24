"use client";

/**
 * The form that adds a knowledge source (SCREENS S-18; PRD AD-02): first the
 * type, then only the fields of this type.
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";

import { FileInput } from "@/components/ui/file-input";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { RadioButton } from "@/components/ui/radio-button";
import { Textarea } from "@/components/ui/textarea";
import type { AdminAuthority } from "@/features/admin/authority-types";
import { AuthorityOptions } from "@/features/admin/components/AuthorityOptions";
import {
  KnowledgeSourceField,
  KnowledgeSourceFormFrame,
  knowledgeSourceControlIds,
} from "@/features/admin/components/KnowledgeSourceFormFrame";
import {
  useKnowledgeSourceFormErrors,
  type KnowledgeSourceFormField,
} from "@/features/admin/hooks/useKnowledgeSourceFormErrors";
import type { KnowledgeSourceFormCloseHandler } from "@/features/admin/hooks/useKnowledgeSourceForms";
import { useCreateKnowledgeSource } from "@/features/admin/hooks/useKnowledgeSourceMutations";
import {
  knowledgeSourceCreateFormSchema,
  type KnowledgeSourceCreateFormInput,
  type NewKnowledgeSource,
} from "@/features/admin/knowledge-source-form-schema";
import { typeMessageKeys } from "@/features/admin/knowledge-source-labels";
import {
  knowledgeSourceTypes,
  type KnowledgeSourceType,
} from "@/features/admin/knowledge-source-types";

// The one field that belongs to each type.
const contentFieldNames = {
  url: "sourceUrl",
  text: "textContent",
  pdf: "file",
} as const satisfies Record<
  KnowledgeSourceType,
  keyof KnowledgeSourceCreateFormInput
>;

/** Give the id of the radio button of one type. */
function getTypeButtonId(sourceType: KnowledgeSourceType): string {
  return `knowledge-source-type-${sourceType}`;
}

/** The props of the form for a new source. */
type KnowledgeSourceCreateFormProps = {
  /** All authorities, also the inactive ones. */
  authorities: readonly AdminAuthority[];
  /** The authority of the filter, chosen from the start; null for none. */
  initialAuthorityId: string | null;
  /** Called once when the form is done. */
  onClosed: KnowledgeSourceFormCloseHandler;
};

/**
 * The form for a new source with its checks and its one request.
 *
 * @param props - See {@link KnowledgeSourceCreateFormProps}.
 * @returns The card with the form.
 */
export function KnowledgeSourceCreateForm({
  authorities,
  initialAuthorityId,
  onClosed,
}: KnowledgeSourceCreateFormProps) {
  const translateSources = useTranslations("adminKnowledgeSources");
  const createSource = useCreateKnowledgeSource();
  const {
    register,
    handleSubmit,
    setError,
    setValue,
    clearErrors,
    trigger,
    control,
    formState: { errors },
  } = useForm<KnowledgeSourceCreateFormInput, unknown, NewKnowledgeSource>({
    resolver: zodResolver(knowledgeSourceCreateFormSchema),
    defaultValues: {
      sourceType: "url",
      authorityId: initialAuthorityId ?? "",
      title: "",
      sourceUrl: "",
      textContent: "",
      file: null,
    },
    mode: "onBlur",
    shouldFocusError: false,
  });
  const sourceType = useWatch({ control, name: "sourceType" });

  const contentLabelTexts = {
    url: translateSources("sourceUrlLabel"),
    text: translateSources("textContentLabel"),
    pdf: translateSources("fileLabel"),
  };
  const contentFieldName = contentFieldNames[sourceType];
  const shownFields: KnowledgeSourceFormField[] = [
    {
      fieldName: "authorityId",
      controlId: knowledgeSourceControlIds.authorityId,
      labelText: translateSources("authorityLabel"),
      errorCode: errors.authorityId?.message,
    },
    {
      fieldName: "title",
      controlId: knowledgeSourceControlIds.title,
      labelText: translateSources("titleLabel"),
      errorCode: errors.title?.message,
    },
    {
      fieldName: contentFieldName,
      controlId: knowledgeSourceControlIds[contentFieldName],
      labelText: contentLabelTexts[sourceType],
      errorCode: errors[contentFieldName]?.message,
    },
  ];
  const formErrors = useKnowledgeSourceFormErrors(
    shownFields,
    createSource.error,
    (fieldName, code) => {
      setError(fieldName, { type: "server", message: code });
    },
  );

  // When the form opens, the focus goes to the type, once.
  useEffect(() => {
    document.getElementById(getTypeButtonId("url"))?.focus();
  }, []);

  // Another type keeps the authority and the title. The file goes away,
  // because a file field that shows again is always empty; the errors of the
  // old type and of the last save go away too.
  function forgetOldType() {
    setValue("file", null);
    clearErrors(["sourceUrl", "textContent", "file"]);
    createSource.reset();
  }

  function sendSource(newSource: NewKnowledgeSource) {
    createSource.mutate(newSource, {
      onSuccess: (createdSource) => {
        onClosed("created", createdSource.title);
      },
      onError: formErrors.showServerErrors,
    });
  }

  return (
    <KnowledgeSourceFormFrame
      titleText={translateSources("createTitle")}
      errorSummaryItems={formErrors.summaryItems}
      errorSummaryRef={formErrors.errorSummaryRef}
      generalErrorText={formErrors.generalErrorText}
      isSaving={createSource.isPending}
      onSubmit={handleSubmit(sendSource, formErrors.showErrorSummary)}
      onCancel={() => {
        onClosed("cancelled");
      }}
    >
      <fieldset className="flex min-w-0 flex-col gap-3">
        <legend className="mb-3 text-small leading-5 font-medium text-foreground">
          {translateSources("typeLegend")}
        </legend>
        {knowledgeSourceTypes.map((type) => (
          <RadioButton
            key={type}
            id={getTypeButtonId(type)}
            value={type}
            {...register("sourceType", { onChange: forgetOldType })}
            // Another type forgets the last save, so not while one runs.
            disabled={createSource.isPending}
          >
            {translateSources(typeMessageKeys[type])}
          </RadioButton>
        ))}
      </fieldset>

      <KnowledgeSourceField
        fieldName="authorityId"
        labelText={translateSources("authorityLabel")}
        errorText={formErrors.getErrorText("authorityId")}
      >
        {(controlProps) => (
          <NativeSelect {...controlProps} {...register("authorityId")}>
            <option value="">{translateSources("authorityPlaceholder")}</option>
            <AuthorityOptions authorities={authorities} />
          </NativeSelect>
        )}
      </KnowledgeSourceField>

      <KnowledgeSourceField
        fieldName="title"
        labelText={translateSources("titleLabel")}
        hintText={translateSources("titleHint")}
        errorText={formErrors.getErrorText("title")}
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
          labelText={contentLabelTexts.url}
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
          labelText={contentLabelTexts.text}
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

      {sourceType === "pdf" && (
        <KnowledgeSourceField
          fieldName="file"
          labelText={contentLabelTexts.pdf}
          hintText={translateSources("fileHint")}
          errorText={formErrors.getErrorText("file")}
        >
          {(controlProps) => (
            // No check on blur: the field loses the focus when the file
            // window opens, before a file is chosen.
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
      )}
    </KnowledgeSourceFormFrame>
  );
}
