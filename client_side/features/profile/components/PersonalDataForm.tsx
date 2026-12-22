"use client";

/**
 * The edit form of the personal data on the profile page (SCREENS S-13;
 * PRD A-04): name, date of birth and address, filled from the own
 * account. It sends only the changed fields with `PATCH /me` and tells
 * its parent how it closed; the parent removes it then, so no typed value
 * stays for the next edit (MEMORY D-237).
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { useMessages, useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm, type Resolver } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages, FieldRow } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  markLabelInText,
  useAddressFieldLabels,
  type FieldLabel,
} from "@/features/profile/address-field-labels";
import { useChangeOwnAccount } from "@/features/profile/hooks/useChangeOwnAccount";
import { getOwnAccountChangeFieldErrors } from "@/features/profile/own-account-change-api-errors";
import {
  buildPersonalDataFormValues,
  createPersonalDataFormSchema,
  getChangedPersonalData,
  type PersonalDataFieldName,
  type PersonalDataFormInput,
  type PersonalDataFormValues,
} from "@/features/profile/personal-data-form-schema";
import type { OwnAccount } from "@/features/users/login-redirect";
import { postalCodeLength } from "@/features/users/personal-data-field-schemas";
import { useApiErrorText } from "@/lib/api";
import { ApiError } from "@/lib/api/client";
import { getTodayInBerlin } from "@/lib/berlin-date";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";

/** How the form closed: saved, nothing to save, or cancelled. */
export type PersonalDataFormCloseResult = "saved" | "unchanged" | "cancelled";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

// The field error text for a server code that has no text of its own.
const fallbackFieldErrorMessageKey: FieldErrorMessageKey = "invalid_format";

// Fields in the order of the form; the error summary keeps this order.
const personalDataFieldNames: PersonalDataFieldName[] = [
  "firstName",
  "lastName",
  "dateOfBirth",
  "addressLine",
  "postalCode",
  "city",
];

// The id of each field's input; labels, hints and errors refer to it.
const fieldIds: Record<PersonalDataFieldName, string> = {
  firstName: "personal-data-first-name",
  lastName: "personal-data-last-name",
  dateOfBirth: "personal-data-date-of-birth",
  addressLine: "personal-data-address-line",
  postalCode: "personal-data-postal-code",
  city: "personal-data-city",
};

// The browser fills a field from saved data (autocomplete), like the
// registration and the profile completion forms.
const fieldAutoCompleteValues: Record<PersonalDataFieldName, string | undefined> =
  {
    firstName: "given-name",
    lastName: "family-name",
    dateOfBirth: undefined,
    addressLine: "address-line1",
    postalCode: "postal-code",
    city: "address-level2",
  };

// The address is German text (UI_DESIGN §12).
const germanTextFieldNames: ReadonlySet<PersonalDataFieldName> = new Set([
  "addressLine",
  "postalCode",
  "city",
]);

/** Give the current time of the device. */
function getSystemTime(): Date {
  return new Date();
}

/** Give the id of a field's hint. */
function getHintId(fieldName: PersonalDataFieldName): string {
  return `${fieldIds[fieldName]}-hint`;
}

/** Give the id of a field's error text. */
function getErrorId(fieldName: PersonalDataFieldName): string {
  return `${fieldIds[fieldName]}-error`;
}

/** Build the label of a field without German words. */
function buildPlainLabel(labelText: string): FieldLabel {
  return { text: labelText, content: labelText };
}

/** The props of the personal data form. */
type PersonalDataFormProps = {
  /** The own account the form starts from. */
  ownAccount: OwnAccount;
  /** Called once when the form is done: saved, unchanged or cancelled. */
  onClosed: (closeResult: PersonalDataFormCloseResult) => void;
  /** Gives the current time for the age check; tests pass a fixed time. */
  getCurrentTime?: () => Date;
};

/**
 * The personal data form with the six fields, the field checks, the save
 * with `PATCH /me` and the Cancel button.
 *
 * @returns The form with its error summary and error alerts.
 */
export function PersonalDataForm({
  ownAccount,
  onClosed,
  getCurrentTime = getSystemTime,
}: PersonalDataFormProps) {
  const translateProfile = useTranslations("profile");
  const translateRegistration = useTranslations("registration");
  const translateCompleteProfile = useTranslations("completeProfile");
  const translateFieldError = useTranslations("fieldErrors");
  const addressFieldLabels = useAddressFieldLabels();
  const fieldErrorMessages = useMessages().fieldErrors;
  const getApiErrorText = useApiErrorText();
  const changeOwnAccount = useChangeOwnAccount();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);

  // The schema is built at every check, so the age check always uses
  // today's date in Berlin, also when the page stays open over midnight.
  const personalDataResolver: Resolver<
    PersonalDataFormInput,
    unknown,
    PersonalDataFormValues
  > = (formValues, context, options) =>
    zodResolver(
      createPersonalDataFormSchema(getTodayInBerlin(getCurrentTime())),
    )(formValues, context, options);

  // The form starts with the saved values. Fields are checked when they
  // lose focus and on submit (UI_DESIGN §11). After a failed submit the
  // focus goes to the error summary, not to the first field.
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<PersonalDataFormInput, unknown, PersonalDataFormValues>({
    resolver: personalDataResolver,
    defaultValues: buildPersonalDataFormValues(ownAccount),
    mode: "onBlur",
    shouldFocusError: false,
  });

  // When the form opens, the focus goes to the first field, once.
  useEffect(() => {
    document.getElementById(fieldIds.firstName)?.focus();
  }, []);

  // After each failed submit, the focus moves to the error summary once it
  // is on the page. react-hook-form sends the errors to React after
  // onInvalid, so the summary can appear one render later; the effect runs
  // after every render, and moves the focus only once per failed submit.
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

  // The label of each field: the name and date labels of the registration
  // and the address labels of the profile completion (MEMORY D-240).
  const fieldLabels: Record<PersonalDataFieldName, FieldLabel> = {
    firstName: buildPlainLabel(translateRegistration("firstNameLabel")),
    lastName: buildPlainLabel(translateRegistration("lastNameLabel")),
    dateOfBirth: buildPlainLabel(translateRegistration("dateOfBirthLabel")),
    ...addressFieldLabels,
  };

  /** Give the text of a field's error, or undefined when it has none. */
  function getFieldErrorText(
    fieldName: PersonalDataFieldName,
  ): string | undefined {
    // A message is a field error code, from the schema or from the
    // server (see sendPersonalData).
    const fieldErrorCode = errors[fieldName]?.message;
    if (fieldErrorCode === undefined) {
      return undefined;
    }

    // A server code is used as a key only when it is an own key of the
    // `fieldErrors` texts; a code without a text gets the format text.
    return translateFieldError(
      Object.hasOwn(fieldErrorMessages, fieldErrorCode)
        ? (fieldErrorCode as FieldErrorMessageKey)
        : fallbackFieldErrorMessageKey,
    );
  }

  // Count failed submits, so the effect above moves the focus each time.
  function showErrorSummary() {
    setFailedSubmitCount((previousCount) => previousCount + 1);
  }

  // Send only the changed fields. With no change nothing is sent and the
  // form closes. Field errors from the server go to their fields and the
  // error summary; any other error is shown above the form.
  function sendPersonalData(formValues: PersonalDataFormValues) {
    const changedPersonalData = getChangedPersonalData(formValues, ownAccount);
    if (Object.keys(changedPersonalData).length === 0) {
      onClosed("unchanged");
      return;
    }

    changeOwnAccount.mutate(changedPersonalData, {
      onSuccess: () => {
        onClosed("saved");
      },
      onError: (error) => {
        const serverFieldErrors = getOwnAccountChangeFieldErrors(error);
        if (serverFieldErrors.length === 0) {
          return;
        }
        for (const { fieldName, code } of serverFieldErrors) {
          setError(fieldName, { type: "server", message: code });
        }
        showErrorSummary();
      },
    });
  }

  /**
   * Render one field: label, input, then its error and hint (Design
   * System v2.1 spec.md §3.4). From 768px there are 16px under each field.
   */
  function renderField(fieldName: PersonalDataFieldName, hintText?: string) {
    const errorText = getFieldErrorText(fieldName);
    return (
      <Field isInFieldRow className="md:pb-4">
        <Label htmlFor={fieldIds[fieldName]}>
          {fieldLabels[fieldName].content}
        </Label>
        <Input
          id={fieldIds[fieldName]}
          type="text"
          lang={germanTextFieldNames.has(fieldName) ? "de" : undefined}
          autoComplete={fieldAutoCompleteValues[fieldName]}
          inputMode={fieldName === "postalCode" ? "numeric" : undefined}
          maxLength={fieldName === "postalCode" ? postalCodeLength : undefined}
          aria-invalid={errorText !== undefined ? true : undefined}
          // The error first, then the hint: the order they show in.
          aria-describedby={joinDescriptionIds([
            errorText !== undefined && getErrorId(fieldName),
            hintText !== undefined && getHintId(fieldName),
          ])}
          {...register(fieldName)}
        />
        <FieldMessages
          errorId={getErrorId(fieldName)}
          errorText={errorText}
          hintId={getHintId(fieldName)}
          hintText={hintText}
        />
      </Field>
    );
  }

  // The errors for the summary, in the order of the form.
  const errorSummaryItems = personalDataFieldNames.flatMap((fieldName) => {
    const errorText = getFieldErrorText(fieldName);
    return errorText === undefined ? [] : [{ fieldName, errorText }];
  });

  // A changed identity that matches another account gets its own text,
  // because the general text tells the user to log in (MEMORY D-240).
  // A 401 or a deleted account ends the session in ExpiredSessionHandler,
  // which loads the login page, so these errors get no alert here.
  const saveError = changeOwnAccount.error;
  const isPossibleExistingAccountShown =
    saveError instanceof ApiError &&
    saveError.code === "possible_existing_account";
  const isGeneralErrorShown =
    saveError !== null &&
    !isPossibleExistingAccountShown &&
    getOwnAccountChangeFieldErrors(saveError).length === 0 &&
    !isEndedSessionError(saveError) &&
    !isAccountDeletedError(saveError);

  return (
    <div className="flex flex-col gap-6">
      {/* Error summary after a failed submit, with a link to each field
          (UI_DESIGN §11). It can take the focus, but not by Tab. */}
      {failedSubmitCount > 0 && errorSummaryItems.length > 0 && (
        <ErrorSummary
          ref={errorSummaryRef}
          title={translateCompleteProfile("errorSummaryTitle")}
          items={errorSummaryItems.map(({ fieldName, errorText }) => ({
            targetId: fieldIds[fieldName],
            text: markLabelInText(
              translateCompleteProfile("errorSummaryItem", {
                fieldLabel: fieldLabels[fieldName].text,
                errorText,
              }),
              fieldLabels[fieldName],
            ),
          }))}
        />
      )}

      {isPossibleExistingAccountShown && (
        <Alert variant="error">
          <AlertTitle>{translateProfile("apiErrorTitle")}</AlertTitle>
          <AlertDescription>
            {translateProfile("possibleExistingAccountText")}
          </AlertDescription>
        </Alert>
      )}

      {/* Every other API error shows the text for its code (RULES §5);
          the typed values stay. */}
      {isGeneralErrorShown && (
        <Alert variant="error">
          <AlertTitle>{translateProfile("apiErrorTitle")}</AlertTitle>
          <AlertDescription>{getApiErrorText(saveError)}</AlertDescription>
        </Alert>
      )}

      <form
        noValidate
        onSubmit={handleSubmit(sendPersonalData, showErrorSummary)}
        className="flex flex-col gap-5"
      >
        {/* One column, two from 768px, three from 1280px (S-13 v2.3
            design.html `field-grid`). */}
        <FieldRow className="md:grid-cols-2 xl:grid-cols-3">
          {renderField("firstName")}
          {renderField("lastName")}
          {renderField("dateOfBirth", translateRegistration("dateOfBirthHint"))}
          {renderField("addressLine")}
          {renderField("postalCode", translateCompleteProfile("postalCodeHint"))}
          {renderField("city")}
        </FieldRow>

        {/* While the request runs, Save shows a spinner and both buttons
            block (UI_DESIGN §11). */}
        <div className="flex flex-col gap-2.5 md:flex-row md:items-center">
          <Button
            type="submit"
            className="btn-sweep"
            isLoading={changeOwnAccount.isPending}
            onMouseDown={keepFieldFocusOnMouseDown}
          >
            {translateProfile("saveButton")}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={changeOwnAccount.isPending}
            onMouseDown={keepFieldFocusOnMouseDown}
            onClick={() => {
              onClosed("cancelled");
            }}
          >
            {translateProfile("cancelButton")}
          </Button>
        </div>
      </form>
    </div>
  );
}
