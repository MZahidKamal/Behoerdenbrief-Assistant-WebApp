"use client";

/**
 * The profile completion form (SCREENS S-08; PRD A-04, A-09): the name and
 * the date of birth from `GET /me`, the address fields, the field checks,
 * and the save with `PATCH /me`. After the save, UserRouteGuard leads the
 * user to the home page; the form itself never navigates.
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowRight } from "lucide-react";
import { useMessages, useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages, FieldRow } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHead } from "@/components/ui/PageHead";
import { UserPage } from "@/components/ui/UserPage";
import {
  markLabelInText,
  useAddressFieldLabels,
} from "@/features/profile/address-field-labels";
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
import { postalCodeLength } from "@/features/users/personal-data-field-schemas";
import { useApiErrorText } from "@/lib/api";
import { cn } from "@/lib/class-name-merge";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";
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

/**
 * The profile completion page (S-08 v1.3 spec.md §2): the page head with
 * the initials and the name line, and the address form in one glass card.
 * It shows nothing while the own account is not known; under
 * UserRouteGuard it is always known.
 *
 * @returns The page head and the card with the address form.
 */
export function ProfileCompletionForm() {
  const translateCompleteProfile = useTranslations("completeProfile");
  const translateFieldError = useTranslations("fieldErrors");
  const fieldLabels = useAddressFieldLabels();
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

  /**
   * Render one address field: label, input, then its error and hint
   * (Design System v2.1 spec.md §3.4). From 768px there are 16px under
   * each field (design.html `addr-grid`).
   */
  function renderAddressField(
    fieldName: ProfileCompletionFieldName,
    hintText?: string,
    className?: string,
  ) {
    const errorText = getFieldErrorText(fieldName);
    return (
      <Field isInFieldRow className={cn("md:pb-4", className)}>
        <Label htmlFor={fieldIds[fieldName]}>
          {fieldLabels[fieldName].content}
        </Label>
        {/* The address is German text (UI_DESIGN §12). */}
        <Input
          id={fieldIds[fieldName]}
          type="text"
          lang="de"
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
    <UserPage>
      <PageHead
        firstName={ownAccount.first_name}
        lastName={ownAccount.last_name}
        title={translateCompleteProfile("title")}
      >
        {/* The values are set apart in --foreground (spec.md §2); a long
            name wraps inside a word. */}
        <p
          data-slot="identity-line"
          className="text-body wrap-anywhere text-muted-foreground"
        >
          {translateCompleteProfile.rich("identityText", {
            firstName: ownAccount.first_name,
            lastName: ownAccount.last_name,
            dateOfBirth: formatIsoDateAsGermanDate(ownAccount.date_of_birth),
            identityValue: (chunks) => (
              <span className="text-foreground">{chunks}</span>
            ),
          })}
        </p>
        <p className="mt-2 max-w-160 text-lead text-muted-foreground">
          {translateCompleteProfile("introText")}
        </p>
      </PageHead>

      {/* The address sheet: 20px between the alert and the form, padding
          24px, 32px from 768px (both from Card), 40px from 1024px. */}
      <Card
        variant="glass"
        className="gap-5 px-(--card-spacing) lg:data-[variant=glass]:[--card-spacing:--spacing(10)]"
      >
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
          className="flex flex-col gap-6 md:gap-2"
        >
          {/* The address grid (spec.md §2): one column; from 768px the
              street on its own row, postal code and city 1 : 2; from
              1024px all three in one row, 2 : 1 : 2. */}
          <FieldRow className="md:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,2fr)]">
            {renderAddressField(
              "addressLine",
              undefined,
              "md:col-span-full lg:col-auto",
            )}
            {renderAddressField(
              "postalCode",
              translateCompleteProfile("postalCodeHint"),
            )}
            {renderAddressField("city")}
          </FieldRow>

          {/* The sheet footer: a 1px line 20px above the button. While the
              request runs, the button blocks a second submit, and the
              spinner takes the place of the arrow (UI_DESIGN §11). */}
          <div
            data-slot="sheet-footer"
            className="flex pt-5 shadow-[inset_0_1px_0_var(--border)]"
          >
            <Button
              type="submit"
              size="lg"
              className="btn-sweep w-full md:w-auto md:px-6"
              isLoading={completeProfile.isPending}
              onMouseDown={keepFieldFocusOnMouseDown}
            >
              {translateCompleteProfile("submit")}
              {!completeProfile.isPending && (
                <ArrowRight aria-hidden="true" data-icon="inline-end" />
              )}
            </Button>
          </div>
        </form>
      </Card>
    </UserPage>
  );
}
