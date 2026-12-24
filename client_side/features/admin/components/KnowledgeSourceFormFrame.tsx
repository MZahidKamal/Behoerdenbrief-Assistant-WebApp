"use client";

/**
 * The parts that the three knowledge source forms share (SCREENS S-18;
 * UI_DESIGN §11): the card with the title, the error summary, the alert, the
 * hint about the old knowledge, and the Save and Cancel buttons; and one
 * field with its label, error and hint.
 */
import { useTranslations } from "next-intl";
import type { ReactNode, RefObject, SubmitEventHandler } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import type { KnowledgeSourceFieldName } from "@/features/admin/knowledge-source-api-errors";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";

/** The id of the control of each field; only one form is open at a time. */
export const knowledgeSourceControlIds: Readonly<
  Record<KnowledgeSourceFieldName, string>
> = {
  authorityId: "knowledge-source-authority",
  title: "knowledge-source-title",
  sourceUrl: "knowledge-source-address",
  textContent: "knowledge-source-text",
  file: "knowledge-source-file",
};

/** The id of the hint that saving removes the old knowledge. */
export const changeHintId = "knowledge-source-change-hint";

/** The props of the form frame. */
type KnowledgeSourceFormFrameProps = {
  titleText: string;
  /** The hint of the change forms; without it, no hint shows. */
  changeHintText?: string;
  /** One link for each field error after a failed submit. */
  errorSummaryItems: ReadonlyArray<{ targetId: string; text: string }>;
  errorSummaryRef: RefObject<HTMLDivElement | null>;
  /** The error that belongs to no field, or null. */
  generalErrorText: string | null;
  isSaving: boolean;
  onSubmit: SubmitEventHandler<HTMLFormElement>;
  onCancel: () => void;
  /** The fields of the form. */
  children: ReactNode;
};

/**
 * The card around the fields of one form.
 *
 * @param props - See {@link KnowledgeSourceFormFrameProps}.
 * @returns The card with the form.
 */
export function KnowledgeSourceFormFrame({
  titleText,
  changeHintText,
  errorSummaryItems,
  errorSummaryRef,
  generalErrorText,
  isSaving,
  onSubmit,
  onCancel,
  children,
}: KnowledgeSourceFormFrameProps) {
  const translateSources = useTranslations("adminKnowledgeSources");

  return (
    <Card>
      <CardContent className="flex min-w-0 flex-col gap-6">
        <h2 className="text-h2 text-foreground">{titleText}</h2>

        {/* It can take the focus, but not by Tab (UI_DESIGN §11). */}
        {errorSummaryItems.length > 0 && (
          <ErrorSummary
            ref={errorSummaryRef}
            title={translateSources("errorSummaryTitle")}
            items={[...errorSummaryItems]}
          />
        )}

        {generalErrorText !== null && (
          <Alert variant="error">
            <AlertTitle>{translateSources("apiErrorTitle")}</AlertTitle>
            <AlertDescription>{generalErrorText}</AlertDescription>
          </Alert>
        )}

        {changeHintText !== undefined && (
          <Alert variant="info">
            <AlertTitle>{translateSources("changeHintTitle")}</AlertTitle>
            <AlertDescription id={changeHintId}>
              {changeHintText}
            </AlertDescription>
          </Alert>
        )}

        <form
          noValidate
          onSubmit={onSubmit}
          className="flex min-w-0 flex-col gap-5"
        >
          {children}

          {/* While the request runs, Save shows a spinner and both buttons
              block (UI_DESIGN §11). */}
          <div className="flex flex-col gap-3 md:flex-row">
            <Button
              type="submit"
              isLoading={isSaving}
              aria-describedby={
                changeHintText === undefined ? undefined : changeHintId
              }
              onMouseDown={keepFieldFocusOnMouseDown}
            >
              {translateSources("saveButton")}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={isSaving}
              onMouseDown={keepFieldFocusOnMouseDown}
              onClick={onCancel}
            >
              {translateSources("cancelButton")}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

/** What the control of a field needs to belong to its label and texts. */
export type KnowledgeSourceControlProps = {
  id: string;
  "aria-invalid": true | undefined;
  "aria-describedby": string | undefined;
};

/** The props of one field. */
type KnowledgeSourceFieldProps = {
  fieldName: KnowledgeSourceFieldName;
  labelText: string;
  hintText?: string;
  /** The error text, or undefined without an error. */
  errorText: string | undefined;
  /** The id of one more text that describes the control. */
  extraDescriptionId?: string;
  /** Builds the control with the given props. */
  children: (controlProps: KnowledgeSourceControlProps) => ReactNode;
};

/**
 * One field: the label, the control, then the error and the hint (Design
 * System v2.1 spec.md §3.4).
 *
 * @param props - See {@link KnowledgeSourceFieldProps}.
 * @returns The field.
 */
export function KnowledgeSourceField({
  fieldName,
  labelText,
  hintText,
  errorText,
  extraDescriptionId,
  children,
}: KnowledgeSourceFieldProps) {
  const controlId = knowledgeSourceControlIds[fieldName];
  const errorId = `${controlId}-error`;
  const hintId = `${controlId}-hint`;
  return (
    <Field>
      <Label htmlFor={controlId}>{labelText}</Label>
      {children({
        id: controlId,
        "aria-invalid": errorText !== undefined ? true : undefined,
        // The error first, then the hint: the order they show in.
        "aria-describedby": joinDescriptionIds([
          errorText !== undefined && errorId,
          hintText !== undefined && hintId,
          extraDescriptionId !== undefined && extraDescriptionId,
        ]),
      })}
      <FieldMessages
        errorId={errorId}
        errorText={errorText}
        hintId={hintId}
        hintText={hintText}
      />
    </Field>
  );
}
