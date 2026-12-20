"use client";

/**
 * The form to add or edit an authority on the admin authorities page
 * (SCREENS S-17; PRD AD-01): name, description, other names (one input for
 * each, at most 20) and the active checkbox. It opens in place of the list,
 * sends only the changed fields when it edits, and tells its parent how it
 * closed; the parent removes it then, so no typed value stays for the next
 * edit (MEMORY D-237).
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { useMessages, useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";
import {
  Controller,
  useFieldArray,
  useForm,
  type FieldPath,
} from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  AUTHORITY_NAME_EXISTS_CODE,
  getAuthorityFieldErrors,
} from "@/features/admin/authority-api-errors";
import {
  authorityFormSchema,
  buildAuthorityCreateRequest,
  buildAuthorityFormValues,
  getChangedAuthorityFields,
  MAXIMUM_ALTERNATIVE_NAMES,
  type AuthorityFormInput,
  type AuthorityFormValues,
} from "@/features/admin/authority-form-schema";
import type { AdminAuthority } from "@/features/admin/authority-types";
import { useChangeAuthority } from "@/features/admin/hooks/useChangeAuthority";
import { useCreateAuthority } from "@/features/admin/hooks/useCreateAuthority";
import { useApiErrorText } from "@/lib/api";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";

/** How the form closed: added, saved, nothing to save, or cancelled. */
export type AuthorityFormCloseResult =
  | "created"
  | "saved"
  | "unchanged"
  | "cancelled";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

// The field error text for a server code that has no text of its own.
const fallbackFieldErrorMessageKey: FieldErrorMessageKey = "invalid_format";

// The ids of the fields; labels, hints and errors refer to them.
const displayNameId = "authority-display-name";
const descriptionId = "authority-description";
const alternativeNamesGroupId = "authority-alternative-names";
const isActiveId = "authority-is-active";

/** The id of the button that adds another other name. */
export const addAlternativeNameButtonId = "authority-add-alternative-name";

/** Give the id of the input of one other name. */
function getAlternativeNameId(rowIndex: number): string {
  return `${alternativeNamesGroupId}-${rowIndex}`;
}

/** The props of the authority form. */
type AuthorityFormProps = {
  /** The authority to edit, or null to add a new one. */
  authority: AdminAuthority | null;
  /**
   * Called once when the form is done. `savedAuthority` is the authority
   * the form worked on (the saved answer, or the unchanged one).
   */
  onClosed: (
    closeResult: AuthorityFormCloseResult,
    savedAuthority: AdminAuthority | null,
  ) => void;
};

/**
 * The authority form with its field checks, the save with `POST` or
 * `PATCH`, and the Cancel button.
 *
 * @param props - The component props.
 * @param props.authority - The authority to edit, or null to add one.
 * @param props.onClosed - Called once when the form is done.
 * @returns The card with the form, its error summary and error alert.
 */
export function AuthorityForm({ authority, onClosed }: AuthorityFormProps) {
  const translateAuthorities = useTranslations("adminAuthorities");
  const translateErrors = useTranslations("errors");
  const translateFieldError = useTranslations("fieldErrors");
  const fieldErrorMessages = useMessages().fieldErrors;
  const getApiErrorText = useApiErrorText();
  const createAuthority = useCreateAuthority();
  const changeAuthority = useChangeAuthority();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);
  // Where the focus goes after the other names changed: to the new input
  // or to the button that adds one.
  const pendingFocusRef = useRef<"newRow" | "addButton" | null>(null);

  // Fields are checked when they lose focus and on submit (UI_DESIGN §11).
  // After a failed submit the focus goes to the error summary.
  const {
    register,
    handleSubmit,
    setError,
    control,
    formState: { errors },
  } = useForm<AuthorityFormInput, unknown, AuthorityFormValues>({
    resolver: zodResolver(authorityFormSchema),
    defaultValues: buildAuthorityFormValues(authority),
    mode: "onBlur",
    shouldFocusError: false,
  });
  const {
    fields: alternativeNameRows,
    append: appendAlternativeName,
    remove: removeAlternativeName,
  } = useFieldArray({ control, name: "alternativeNames" });
  const alternativeNameCount = alternativeNameRows.length;

  // When the form opens, the focus goes to the name field, once.
  useEffect(() => {
    document.getElementById(displayNameId)?.focus();
  }, []);

  // After the other names changed, the focus goes to the new input or to
  // the Add button, once per change.
  useEffect(() => {
    const pendingFocus = pendingFocusRef.current;
    pendingFocusRef.current = null;
    if (pendingFocus === "newRow") {
      document.getElementById(getAlternativeNameId(alternativeNameCount - 1))?.focus();
    } else if (pendingFocus === "addButton") {
      document.getElementById(addAlternativeNameButtonId)?.focus();
    }
  }, [alternativeNameCount]);

  // After each failed submit, the focus moves to the error summary once it
  // is on the page (the summary can appear one render after the submit).
  useEffect(() => {
    const errorSummaryElement = errorSummaryRef.current;
    if (
      failedSubmitCount === focusedFailedSubmitCountRef.current ||
      errorSummaryElement === null
    ) {
      return;
    }
    focusedFailedSubmitCountRef.current = failedSubmitCount;
    errorSummaryElement.focus();
  });

  /**
   * Give the text of an error code, or undefined when there is no error.
   * A message is a field error code, from the schema or from the server.
   */
  function getErrorText(
    errorCode: string | undefined,
    isAlternativeNameList = false,
  ): string | undefined {
    if (errorCode === undefined) {
      return undefined;
    }
    if (errorCode === AUTHORITY_NAME_EXISTS_CODE) {
      return translateErrors(AUTHORITY_NAME_EXISTS_CODE);
    }
    // Two equal other names give `invalid_format` for the whole list.
    if (isAlternativeNameList && errorCode === "invalid_format") {
      return translateAuthorities("alternativeNamesDuplicateText");
    }
    // A server code is used as a key only when it is an own key of the
    // `fieldErrors` texts; a code without a text gets the format text.
    return translateFieldError(
      Object.hasOwn(fieldErrorMessages, errorCode)
        ? (errorCode as FieldErrorMessageKey)
        : fallbackFieldErrorMessageKey,
    );
  }

  // Count failed submits, so the effect above moves the focus each time.
  function showErrorSummary() {
    setFailedSubmitCount((previousCount) => previousCount + 1);
  }

  // Field errors from the server go to their fields and the error summary;
  // any other error is shown above the form by the alert below.
  function showServerFieldErrors(error: unknown) {
    const serverFieldErrors = getAuthorityFieldErrors(
      error,
      alternativeNameCount,
    );
    if (serverFieldErrors.length === 0) {
      return;
    }
    for (const { fieldPath, code } of serverFieldErrors) {
      // The error of the whole list of other names lives at `.root`, where
      // the resolver puts it too. The type of `setError` does not list that
      // path, but react-hook-form sets any path.
      setError(fieldPath as FieldPath<AuthorityFormInput>, {
        type: "server",
        message: code,
      });
    }
    showErrorSummary();
  }

  // Add: one POST. Edit: one PATCH with only the changed fields; with no
  // change nothing is sent and the form closes.
  function sendAuthority(formValues: AuthorityFormValues) {
    if (authority === null) {
      createAuthority.mutate(buildAuthorityCreateRequest(formValues), {
        onSuccess: (createdAuthority) => {
          onClosed("created", createdAuthority);
        },
        onError: showServerFieldErrors,
      });
      return;
    }

    const changedFields = getChangedAuthorityFields(formValues, authority);
    if (Object.keys(changedFields).length === 0) {
      onClosed("unchanged", authority);
      return;
    }
    changeAuthority.mutate(
      { authorityId: authority.id, changes: changedFields },
      {
        onSuccess: (savedAuthority) => {
          onClosed("saved", savedAuthority);
        },
        onError: showServerFieldErrors,
      },
    );
  }

  const displayNameLabelText = translateAuthorities("displayNameLabel");
  const descriptionLabelText = translateAuthorities("descriptionLabel");
  const alternativeNamesLegendText = translateAuthorities(
    "alternativeNamesLegend",
  );

  const displayNameErrorText = getErrorText(errors.displayName?.message);
  const descriptionErrorText = getErrorText(errors.description?.message);
  const alternativeNamesErrorText = getErrorText(
    errors.alternativeNames?.root?.message,
    true,
  );

  // The errors for the summary, in the order of the form.
  const errorSummaryEntries: Array<{
    targetId: string;
    fieldLabel: string;
    errorText: string;
  }> = [];
  if (displayNameErrorText !== undefined) {
    errorSummaryEntries.push({
      targetId: displayNameId,
      fieldLabel: displayNameLabelText,
      errorText: displayNameErrorText,
    });
  }
  if (descriptionErrorText !== undefined) {
    errorSummaryEntries.push({
      targetId: descriptionId,
      fieldLabel: descriptionLabelText,
      errorText: descriptionErrorText,
    });
  }
  if (alternativeNamesErrorText !== undefined) {
    errorSummaryEntries.push({
      // The list error leads to the first other name, or to the Add button
      // when there is none.
      targetId:
        alternativeNameCount > 0
          ? getAlternativeNameId(0)
          : addAlternativeNameButtonId,
      fieldLabel: alternativeNamesLegendText,
      errorText: alternativeNamesErrorText,
    });
  }
  const alternativeNameRowErrorTexts = alternativeNameRows.map(
    (_alternativeNameRow, rowIndex) =>
      getErrorText(errors.alternativeNames?.[rowIndex]?.value?.message),
  );
  alternativeNameRowErrorTexts.forEach((errorText, rowIndex) => {
    if (errorText !== undefined) {
      errorSummaryEntries.push({
        targetId: getAlternativeNameId(rowIndex),
        fieldLabel: translateAuthorities("alternativeNameLabel", {
          number: rowIndex + 1,
        }),
        errorText,
      });
    }
  });

  // Any other API error shows the text for its code above the form; the
  // typed values stay. A 401 or a deleted account ends the session in
  // ExpiredSessionHandler, which loads the login page, so these errors get
  // no alert here.
  const saveError = createAuthority.error ?? changeAuthority.error;
  const isGeneralErrorShown =
    saveError !== null &&
    getAuthorityFieldErrors(saveError, alternativeNameCount).length === 0 &&
    !isEndedSessionError(saveError) &&
    !isAccountDeletedError(saveError);
  const isSaving = createAuthority.isPending || changeAuthority.isPending;
  const isAlternativeNameListFull =
    alternativeNameCount >= MAXIMUM_ALTERNATIVE_NAMES;
  const alternativeNamesHintId = `${alternativeNamesGroupId}-hint`;
  const alternativeNamesErrorId = `${alternativeNamesGroupId}-error`;
  const alternativeNamesFullId = `${alternativeNamesGroupId}-full`;

  return (
    <Card>
      <CardContent className="flex flex-col gap-6">
        <h2 className="text-h2 text-foreground">
          {translateAuthorities(authority === null ? "createTitle" : "editTitle")}
        </h2>

        {/* Error summary after a failed submit, with a link to each field
            (UI_DESIGN §11). It can take the focus, but not by Tab. */}
        {failedSubmitCount > 0 && errorSummaryEntries.length > 0 && (
          <ErrorSummary
            ref={errorSummaryRef}
            title={translateAuthorities("errorSummaryTitle")}
            items={errorSummaryEntries.map(
              ({ targetId, fieldLabel, errorText }) => ({
                targetId,
                text: translateAuthorities("errorSummaryItem", {
                  fieldLabel,
                  errorText,
                }),
              }),
            )}
          />
        )}

        {isGeneralErrorShown && (
          <Alert variant="error">
            <AlertTitle>{translateAuthorities("apiErrorTitle")}</AlertTitle>
            <AlertDescription>{getApiErrorText(saveError)}</AlertDescription>
          </Alert>
        )}

        <form
          noValidate
          onSubmit={handleSubmit(sendAuthority, showErrorSummary)}
          className="flex flex-col gap-5"
        >
          <div className="flex flex-col gap-2">
            <Label htmlFor={displayNameId}>{displayNameLabelText}</Label>
            <p
              id={`${displayNameId}-hint`}
              className="text-small text-muted-foreground"
            >
              {translateAuthorities("displayNameHint")}
            </p>
            <Input
              id={displayNameId}
              type="text"
              lang="de"
              autoComplete="off"
              aria-invalid={displayNameErrorText !== undefined ? true : undefined}
              aria-describedby={joinDescriptionIds([
                `${displayNameId}-hint`,
                displayNameErrorText !== undefined && `${displayNameId}-error`,
              ])}
              {...register("displayName")}
            />
            {displayNameErrorText !== undefined && (
              <p
                id={`${displayNameId}-error`}
                className="text-small text-destructive"
              >
                {displayNameErrorText}
              </p>
            )}
          </div>

          <div className="flex flex-col gap-2">
            <Label htmlFor={descriptionId}>{descriptionLabelText}</Label>
            <p
              id={`${descriptionId}-hint`}
              className="text-small text-muted-foreground"
            >
              {translateAuthorities("descriptionHint")}
            </p>
            <Input
              id={descriptionId}
              type="text"
              lang="de"
              autoComplete="off"
              aria-invalid={descriptionErrorText !== undefined ? true : undefined}
              aria-describedby={joinDescriptionIds([
                `${descriptionId}-hint`,
                descriptionErrorText !== undefined && `${descriptionId}-error`,
              ])}
              {...register("description")}
            />
            {descriptionErrorText !== undefined && (
              <p
                id={`${descriptionId}-error`}
                className="text-small text-destructive"
              >
                {descriptionErrorText}
              </p>
            )}
          </div>

          {/* One input for each other name; a Remove button beside it. */}
          <fieldset
            className="flex min-w-0 flex-col gap-3"
            aria-describedby={joinDescriptionIds([
              alternativeNamesHintId,
              alternativeNamesErrorText !== undefined && alternativeNamesErrorId,
            ])}
          >
            <legend className="text-small leading-5 font-medium text-foreground">
              {alternativeNamesLegendText}
            </legend>
            <p
              id={alternativeNamesHintId}
              className="text-small text-muted-foreground"
            >
              {translateAuthorities("alternativeNamesHint")}
            </p>
            {alternativeNamesErrorText !== undefined && (
              <p
                id={alternativeNamesErrorId}
                className="text-small text-destructive"
              >
                {alternativeNamesErrorText}
              </p>
            )}

            {alternativeNameRows.map((alternativeNameRow, rowIndex) => {
              const rowErrorText = alternativeNameRowErrorTexts[rowIndex];
              const rowNumber = rowIndex + 1;
              return (
                <div key={alternativeNameRow.id} className="flex flex-col gap-2">
                  <Label htmlFor={getAlternativeNameId(rowIndex)}>
                    {translateAuthorities("alternativeNameLabel", {
                      number: rowNumber,
                    })}
                  </Label>
                  <div className="flex flex-col gap-2 md:flex-row md:items-start">
                    <Input
                      id={getAlternativeNameId(rowIndex)}
                      type="text"
                      lang="de"
                      autoComplete="off"
                      className="md:flex-1"
                      aria-invalid={rowErrorText !== undefined ? true : undefined}
                      aria-describedby={
                        rowErrorText !== undefined
                          ? `${getAlternativeNameId(rowIndex)}-error`
                          : undefined
                      }
                      {...register(`alternativeNames.${rowIndex}.value`)}
                    />
                    <Button
                      type="button"
                      variant="outline"
                      disabled={isSaving}
                      aria-label={translateAuthorities(
                        "removeAlternativeNameLabel",
                        { number: rowNumber },
                      )}
                      onMouseDown={keepFieldFocusOnMouseDown}
                      onClick={() => {
                        pendingFocusRef.current = "addButton";
                        removeAlternativeName(rowIndex);
                      }}
                    >
                      {translateAuthorities("removeAlternativeNameButton")}
                    </Button>
                  </div>
                  {rowErrorText !== undefined && (
                    <p
                      id={`${getAlternativeNameId(rowIndex)}-error`}
                      className="text-small text-destructive"
                    >
                      {rowErrorText}
                    </p>
                  )}
                </div>
              );
            })}

            <Button
              id={addAlternativeNameButtonId}
              type="button"
              variant="outline"
              className="self-start"
              disabled={isSaving || isAlternativeNameListFull}
              aria-describedby={
                isAlternativeNameListFull ? alternativeNamesFullId : undefined
              }
              onMouseDown={keepFieldFocusOnMouseDown}
              onClick={() => {
                pendingFocusRef.current = "newRow";
                appendAlternativeName({ value: "" });
              }}
            >
              {translateAuthorities("addAlternativeNameButton")}
            </Button>
            {isAlternativeNameListFull && (
              <p
                id={alternativeNamesFullId}
                className="text-small text-muted-foreground"
              >
                {translateAuthorities("alternativeNamesFullText")}
              </p>
            )}
          </fieldset>

          <div className="flex flex-col gap-1">
            <div className="flex items-start gap-3 py-0.5">
              <Controller
                control={control}
                name="isActive"
                render={({ field }) => (
                  // A native button carries the id, so a link to the
                  // checkbox moves the focus to the visible box.
                  <Checkbox
                    id={isActiveId}
                    nativeButton
                    render={<button type="button" />}
                    name={field.name}
                    checked={field.value}
                    onCheckedChange={(isChecked) => field.onChange(isChecked)}
                    onBlur={field.onBlur}
                    className="mt-px"
                    aria-labelledby={`${isActiveId}-label`}
                    aria-describedby={`${isActiveId}-hint`}
                  />
                )}
              />
              <Label
                id={`${isActiveId}-label`}
                htmlFor={isActiveId}
                className="text-small font-normal text-foreground"
              >
                {translateAuthorities("activeLabel")}
              </Label>
            </div>
            <p
              id={`${isActiveId}-hint`}
              className="pl-8 text-small text-muted-foreground"
            >
              {translateAuthorities("activeHint")}
            </p>
          </div>

          {/* While the request runs, Save shows a spinner and both buttons
              block (UI_DESIGN §11). */}
          <div className="flex flex-col gap-3 md:flex-row">
            <Button
              type="submit"
              isLoading={isSaving}
              onMouseDown={keepFieldFocusOnMouseDown}
            >
              {translateAuthorities("saveButton")}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={isSaving}
              onMouseDown={keepFieldFocusOnMouseDown}
              onClick={() => {
                onClosed("cancelled", authority);
              }}
            >
              {translateAuthorities("cancelButton")}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
