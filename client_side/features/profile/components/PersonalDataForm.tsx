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
import {
  useEffect,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
} from "react";
import { useForm, type Resolver } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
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
import { useApiErrorText } from "@/lib/api";
import { ApiError } from "@/lib/api/client";
import { getTodayInBerlin } from "@/lib/berlin-date";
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

/** Join the ids of the texts that describe a field, or give undefined. */
function joinDescriptionIds(
  descriptionIds: Array<string | false>,
): string | undefined {
  const presentIds = descriptionIds.filter(
    (descriptionId): descriptionId is string => descriptionId !== false,
  );
  return presentIds.length > 0 ? presentIds.join(" ") : undefined;
}

/**
 * Keep the focus in the field while the mouse is down on Save or Cancel.
 * Without this, the field's blur check can show an error line that moves
 * the button before the mouse goes up, so the click is lost (MEMORY D-240).
 *
 * @param mouseDownEvent - The mousedown event of the button.
 */
function keepFieldFocusOnMouseDown(
  mouseDownEvent: ReactMouseEvent<HTMLButtonElement>,
) {
  mouseDownEvent.preventDefault();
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
  const fieldLabelTexts: Record<PersonalDataFieldName, string> = {
    firstName: translateRegistration("firstNameLabel"),
    lastName: translateRegistration("lastNameLabel"),
    dateOfBirth: translateRegistration("dateOfBirthLabel"),
    addressLine: translateCompleteProfile("addressLineLabel"),
    postalCode: translateCompleteProfile("postalCodeLabel"),
    city: translateCompleteProfile("cityLabel"),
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

  /** Render one field with its label, hint and error text. */
  function renderField(fieldName: PersonalDataFieldName, hintText?: string) {
    const errorText = getFieldErrorText(fieldName);
    return (
      <div className="flex flex-col gap-2">
        <Label htmlFor={fieldIds[fieldName]}>{fieldLabelTexts[fieldName]}</Label>
        {hintText !== undefined && (
          <p id={getHintId(fieldName)} className="text-small text-muted-foreground">
            {hintText}
          </p>
        )}
        <Input
          id={fieldIds[fieldName]}
          type="text"
          lang={germanTextFieldNames.has(fieldName) ? "de" : undefined}
          autoComplete={fieldAutoCompleteValues[fieldName]}
          inputMode={fieldName === "postalCode" ? "numeric" : undefined}
          aria-invalid={errorText !== undefined ? true : undefined}
          aria-describedby={joinDescriptionIds([
            hintText !== undefined && getHintId(fieldName),
            errorText !== undefined && getErrorId(fieldName),
          ])}
          {...register(fieldName)}
        />
        {errorText !== undefined && (
          <p id={getErrorId(fieldName)} className="text-small text-destructive">
            {errorText}
          </p>
        )}
      </div>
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
        <Alert variant="error" ref={errorSummaryRef} tabIndex={-1}>
          <AlertTitle>{translateCompleteProfile("errorSummaryTitle")}</AlertTitle>
          <AlertDescription>
            <ul className="list-disc pl-5">
              {errorSummaryItems.map(({ fieldName, errorText }) => (
                <li key={fieldName}>
                  <a href={`#${fieldIds[fieldName]}`}>
                    {translateCompleteProfile("errorSummaryItem", {
                      fieldLabel: fieldLabelTexts[fieldName],
                      errorText,
                    })}
                  </a>
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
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
        {renderField("firstName")}
        {renderField("lastName")}
        {renderField("dateOfBirth", translateRegistration("dateOfBirthHint"))}
        {renderField("addressLine")}

        {/* Postal code and city share one row from the tablet width
            (UI_DESIGN §11). */}
        <div className="grid gap-5 md:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
          {renderField("postalCode", translateCompleteProfile("postalCodeHint"))}
          {renderField("city")}
        </div>

        {/* While the request runs, Save shows a spinner and both buttons
            block (UI_DESIGN §11). */}
        <div className="flex flex-col gap-3 md:flex-row">
          <Button
            type="submit"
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
