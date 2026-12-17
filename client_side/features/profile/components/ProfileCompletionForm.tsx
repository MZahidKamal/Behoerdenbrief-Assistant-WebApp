"use client";

/**
 * The profile completion form (SCREENS S-08; PRD A-04, A-09): the name and
 * the date of birth from `GET /me`, the address fields, the field checks,
 * and the save with `PATCH /me`. After the save, UserRouteGuard leads the
 * user to the home page; the form itself never navigates.
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { useMessages, useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useChangeOwnAccount } from "@/features/profile/hooks/useChangeOwnAccount";
import { getProfileCompletionFieldErrors } from "@/features/profile/profile-completion-api-errors";
import {
  profileCompletionFormSchema,
  toProfileCompletionRequest,
  type ProfileCompletionFieldName,
  type ProfileCompletionFormInput,
  type ProfileCompletionFormValues,
} from "@/features/profile/profile-completion-form-schema";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { useApiErrorText } from "@/lib/api";
import { formatIsoDateAsGermanDate } from "@/lib/german-date";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

// The field error text for a server code that has no text of its own.
const fallbackFieldErrorMessageKey: FieldErrorMessageKey = "invalid_format";

// Fields in the order of the form; the error summary keeps this order.
const profileCompletionFieldNames: ProfileCompletionFieldName[] = [
  "addressLine",
  "postalCode",
  "city",
];

// The id of each field's input; labels, hints and errors refer to it.
const fieldIds: Record<ProfileCompletionFieldName, string> = {
  addressLine: "profile-completion-address-line",
  postalCode: "profile-completion-postal-code",
  city: "profile-completion-city",
};

// The key of each field's label text in the `completeProfile` messages.
const fieldLabelKeys = {
  addressLine: "addressLineLabel",
  postalCode: "postalCodeLabel",
  city: "cityLabel",
} as const satisfies Record<
  ProfileCompletionFieldName,
  keyof Messages["completeProfile"]
>;

// The browser fills each field from the saved address (autocomplete).
const fieldAutoCompleteValues: Record<ProfileCompletionFieldName, string> = {
  addressLine: "address-line1",
  postalCode: "postal-code",
  city: "address-level2",
};

// An empty form.
const emptyFormValues: ProfileCompletionFormInput = {
  addressLine: "",
  postalCode: "",
  city: "",
};

/** Give the id of a field's hint. */
function getHintId(fieldName: ProfileCompletionFieldName): string {
  return `${fieldIds[fieldName]}-hint`;
}

/** Give the id of a field's error text. */
function getErrorId(fieldName: ProfileCompletionFieldName): string {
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
 * The profile completion form inside one card. It shows nothing while
 * the own account is not known; under UserRouteGuard it is always known.
 *
 * @returns The card with the title, the name line and the address form.
 */
export function ProfileCompletionForm() {
  const translateCompleteProfile = useTranslations("completeProfile");
  const translateFieldError = useTranslations("fieldErrors");
  const fieldErrorMessages = useMessages().fieldErrors;
  const getApiErrorText = useApiErrorText();
  const ownAccountQuery = useOwnAccount();
  const completeProfile = useChangeOwnAccount();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);

  // Fields are checked when they lose focus and on submit (UI_DESIGN §11).
  // After a failed submit the focus goes to the error summary, not to
  // the first field.
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<
    ProfileCompletionFormInput,
    unknown,
    ProfileCompletionFormValues
  >({
    resolver: zodResolver(profileCompletionFormSchema),
    defaultValues: emptyFormValues,
    mode: "onBlur",
    shouldFocusError: false,
  });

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

  const ownAccount = ownAccountQuery.data;
  if (ownAccount === undefined) {
    return null;
  }

  /** Give the text of a field's error, or undefined when it has none. */
  function getFieldErrorText(
    fieldName: ProfileCompletionFieldName,
  ): string | undefined {
    // A message is a field error code, from the schema or from the
    // server (see sendAddress).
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

  // Send the checked address. Field errors from the server go to their
  // fields and the error summary; any other error is shown above the form.
  function sendAddress(formValues: ProfileCompletionFormValues) {
    completeProfile.mutate(toProfileCompletionRequest(formValues), {
      onError: (error) => {
        const serverFieldErrors = getProfileCompletionFieldErrors(error);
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

  /** Render one address field with its label, hint and error text. */
  function renderAddressField(
    fieldName: ProfileCompletionFieldName,
    hintText?: string,
  ) {
    const errorText = getFieldErrorText(fieldName);
    return (
      <div className="flex flex-col gap-2">
        <Label htmlFor={fieldIds[fieldName]}>
          {translateCompleteProfile(fieldLabelKeys[fieldName])}
        </Label>
        {hintText !== undefined && (
          <p id={getHintId(fieldName)} className="text-small text-muted-foreground">
            {hintText}
          </p>
        )}
        {/* The address is German text (UI_DESIGN §12). */}
        <Input
          id={fieldIds[fieldName]}
          type="text"
          lang="de"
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
  const errorSummaryItems = profileCompletionFieldNames.flatMap((fieldName) => {
    const errorText = getFieldErrorText(fieldName);
    return errorText === undefined ? [] : [{ fieldName, errorText }];
  });

  // A 401 or a deleted account ends the session in ExpiredSessionHandler,
  // which loads the login page, so these errors get no alert here.
  const saveError = completeProfile.error;
  const isGeneralErrorShown =
    saveError !== null &&
    getProfileCompletionFieldErrors(saveError).length === 0 &&
    !isEndedSessionError(saveError) &&
    !isAccountDeletedError(saveError);

  return (
    <Card className="mx-auto w-full max-w-160">
      <CardContent className="flex flex-col gap-6">
        <div className="flex flex-col gap-2">
          <h1 className="text-h1 text-foreground">
            {translateCompleteProfile("title")}
          </h1>
          <p className="text-body text-foreground">
            {translateCompleteProfile("introText")}
          </p>
          <p className="text-body text-foreground">
            {translateCompleteProfile("identityText", {
              firstName: ownAccount.first_name,
              lastName: ownAccount.last_name,
              dateOfBirth: formatIsoDateAsGermanDate(ownAccount.date_of_birth),
            })}
          </p>
        </div>

        {/* Error summary after a failed submit, with a link to each field
            (UI_DESIGN §11). It can take the focus, but not by Tab. */}
        {failedSubmitCount > 0 && errorSummaryItems.length > 0 && (
          <Alert variant="error" ref={errorSummaryRef} tabIndex={-1}>
            <AlertTitle>
              {translateCompleteProfile("errorSummaryTitle")}
            </AlertTitle>
            <AlertDescription>
              <ul className="list-disc pl-5">
                {errorSummaryItems.map(({ fieldName, errorText }) => (
                  <li key={fieldName}>
                    <a href={`#${fieldIds[fieldName]}`}>
                      {translateCompleteProfile("errorSummaryItem", {
                        fieldLabel: translateCompleteProfile(
                          fieldLabelKeys[fieldName],
                        ),
                        errorText,
                      })}
                    </a>
                  </li>
                ))}
              </ul>
            </AlertDescription>
          </Alert>
        )}

        {/* Every other API error shows the text for its code (RULES §5);
            the typed values stay. */}
        {isGeneralErrorShown && (
          <Alert variant="error">
            <AlertTitle>{translateCompleteProfile("apiErrorTitle")}</AlertTitle>
            <AlertDescription>{getApiErrorText(saveError)}</AlertDescription>
          </Alert>
        )}

        <form
          noValidate
          onSubmit={handleSubmit(sendAddress, showErrorSummary)}
          className="flex flex-col gap-5"
        >
          {renderAddressField("addressLine")}

          {/* Postal code and city share one row from the tablet width
              (UI_DESIGN §11). */}
          <div className="grid gap-5 md:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
            {renderAddressField(
              "postalCode",
              translateCompleteProfile("postalCodeHint"),
            )}
            {renderAddressField("city")}
          </div>

          {/* While the request runs, the button shows a spinner and blocks
              a second submit (UI_DESIGN §11). */}
          <Button
            type="submit"
            className="w-full"
            isLoading={completeProfile.isPending}
          >
            {translateCompleteProfile("submit")}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
