"use client";

/**
 * The register form (SCREENS S-04; PRD A-01, A-06, A-07, A-10): the
 * fields, both consents with the disclaimer text, the field checks, the
 * submit and the API answer: the code page after success, the two 409
 * hints, server field errors and a general text for other errors.
 */
import { zodResolver } from "@hookform/resolvers/zod";
import { cn } from "@/lib/class-name-merge";
import {
  ArrowRight,
  ChevronRight,
  ExternalLink,
  Eye,
  EyeOff,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMessages, useTranslations, type Messages } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Controller, useForm, type Resolver } from "react-hook-form";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  Button,
  buttonVariants,
  linkClassName,
} from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useCreateRegistration } from "@/features/users/hooks/useCreateRegistration";
import { getRegistrationFieldErrors } from "@/features/users/registration-api-errors";
import { rememberRegistrationEmail } from "@/features/users/registration-email-store";
import {
  createRegistrationFormSchema,
  toRegistrationRequest,
  type RegistrationFieldName,
  type RegistrationFormInput,
  type RegistrationFormValues,
} from "@/features/users/registration-form-schema";
import { useApiErrorText } from "@/lib/api";
import { ApiError } from "@/lib/api/client";
import { getTodayInBerlin } from "@/lib/berlin-date";
import { joinDescriptionIds } from "@/lib/form-fields";

/** One of the two consent checkboxes. */
type ConsentFieldName = "disclaimerAccepted" | "privacyTermsAccepted";

/** One key of the `fieldErrors` group in the message files. */
type FieldErrorMessageKey = keyof Messages["fieldErrors"];

/** The two 409 answers that have their own hint (PRD A-07, A-10). */
type AccountResultCode = "possible_existing_account" | "reactivation_available";

// The field error text for a server code that has no text of its own.
const fallbackFieldErrorMessageKey: FieldErrorMessageKey = "invalid_format";

// Fields in the order of the form; the error summary keeps this order.
const registrationFieldNames: RegistrationFieldName[] = [
  "email",
  "firstName",
  "lastName",
  "dateOfBirth",
  "password",
  "disclaimerAccepted",
  "privacyTermsAccepted",
];

// The id of each field's input or visible checkbox; labels, hints, errors
// and the error summary links refer to it.
const fieldIds: Record<RegistrationFieldName, string> = {
  email: "registration-email",
  firstName: "registration-first-name",
  lastName: "registration-last-name",
  dateOfBirth: "registration-date-of-birth",
  password: "registration-password",
  disclaimerAccepted: "registration-disclaimer-accepted",
  privacyTermsAccepted: "registration-privacy-terms-accepted",
};

// The key of each field's label text in the `registration` messages.
const fieldLabelKeys = {
  email: "emailLabel",
  firstName: "firstNameLabel",
  lastName: "lastNameLabel",
  dateOfBirth: "dateOfBirthLabel",
  password: "passwordLabel",
  disclaimerAccepted: "disclaimerConsentLabel",
  privacyTermsAccepted: "privacyConsentLabel",
} as const satisfies Record<
  RegistrationFieldName,
  keyof Messages["registration"]
>;

// The parts of the disclaimer (PRD §10), in this order.
const disclaimerTextKeys = [
  "disclaimerSupportingTool",
  "disclaimerNotLegalAdvice",
  "disclaimerCheckInformation",
  "disclaimerUserDecides",
  "disclaimerContactHelp",
] as const;

// An empty form: no text and no consent given.
const emptyFormValues: RegistrationFormInput = {
  email: "",
  firstName: "",
  lastName: "",
  dateOfBirth: "",
  password: "",
  disclaimerAccepted: false,
  privacyTermsAccepted: false,
};

/** Give the id of a field's label. */
function getLabelId(fieldName: RegistrationFieldName): string {
  return `${fieldIds[fieldName]}-label`;
}

/** Give the id of a field's hint. */
function getHintId(fieldName: RegistrationFieldName): string {
  return `${fieldIds[fieldName]}-hint`;
}

/** Give the id of a field's error text. */
function getErrorId(fieldName: RegistrationFieldName): string {
  return `${fieldIds[fieldName]}-error`;
}

/** Give the current time of the device. */
function getSystemTime(): Date {
  return new Date();
}

/** Give the 409 code that has its own hint, or null for any other error. */
function getAccountResultCode(error: unknown): AccountResultCode | null {
  if (!(error instanceof ApiError)) {
    return null;
  }
  return error.code === "possible_existing_account" ||
    error.code === "reactivation_available"
    ? error.code
    : null;
}

/** Props of {@link FieldFrame}. */
type FieldFrameProps = {
  /** The field the frame belongs to. */
  fieldName: RegistrationFieldName;
  /** The visible label text. */
  labelText: string;
  /** Optional hint below the label, for example a format. */
  hintText?: string;
  /** The field's error text, when it has an error. */
  errorText?: string;
  /** The input element. */
  children: ReactNode;
};

/**
 * The label, the hint, the input and the error text of one text field
 * (UI_DESIGN §11: label above, hint below the label, error under the
 * field).
 */
function FieldFrame({
  fieldName,
  labelText,
  hintText,
  errorText,
  children,
}: FieldFrameProps) {
  return (
    // 6px from label to hint to input (S-04 spec.md §3.2); min-w-0 keeps
    // a long Bengali label from widening its grid column.
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label id={getLabelId(fieldName)} htmlFor={fieldIds[fieldName]}>
        {labelText}
      </Label>
      {hintText !== undefined && (
        <p
          id={getHintId(fieldName)}
          className="text-small leading-5 text-muted-foreground"
        >
          {hintText}
        </p>
      )}
      {children}
      {errorText !== undefined && (
        <p id={getErrorId(fieldName)} className="text-small text-destructive">
          {errorText}
        </p>
      )}
    </div>
  );
}

/** Props of {@link RegistrationForm}. */
export type RegistrationFormProps = {
  /** Gives the current time for the age check; tests pass a fixed time. */
  getCurrentTime?: () => Date;
};

/**
 * The register form with field checks, error summary, consents and the
 * submit to `POST /api/v1/registrations`.
 *
 * @param props - See {@link RegistrationFormProps}.
 * @returns The form with its title and the link to the login page.
 */
export function RegistrationForm({
  getCurrentTime = getSystemTime,
}: RegistrationFormProps) {
  const translateRegistration = useTranslations("registration");
  const translateFieldError = useTranslations("fieldErrors");
  const fieldErrorMessages = useMessages().fieldErrors;
  const getApiErrorText = useApiErrorText();
  const createRegistration = useCreateRegistration();
  const router = useRouter();
  const errorSummaryRef = useRef<HTMLDivElement>(null);
  // The failed submit whose summary already took the focus.
  const focusedFailedSubmitCountRef = useRef(0);
  const resultAlertRef = useRef<HTMLDivElement>(null);
  const [isPasswordVisible, setIsPasswordVisible] = useState(false);
  const [failedSubmitCount, setFailedSubmitCount] = useState(0);

  // The schema is built at every check, so the age check always uses
  // today's date in Berlin, also when the page stays open over midnight.
  const registrationResolver: Resolver<
    RegistrationFormInput,
    unknown,
    RegistrationFormValues
  > = (formValues, context, options) =>
    zodResolver(
      createRegistrationFormSchema(getTodayInBerlin(getCurrentTime())),
    )(formValues, context, options);

  // Fields are checked when they lose focus and on submit (UI_DESIGN §11).
  // After a failed submit the focus goes to the error summary, not to
  // the first field.
  const {
    register,
    control,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<RegistrationFormInput, unknown, RegistrationFormValues>({
    resolver: registrationResolver,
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

  // The 409 answer that has its own hint, or null.
  const accountResultCode = getAccountResultCode(createRegistration.error);

  // After a 409 answer, the focus moves to its hint, so a screen reader
  // reads it (an info alert has no alert role). Each answer is a new
  // error object, so the focus also moves after a second equal answer.
  useEffect(() => {
    if (accountResultCode !== null) {
      resultAlertRef.current?.focus();
    }
  }, [accountResultCode, createRegistration.error]);

  /** Give the text of a field's error, or undefined when it has none. */
  function getFieldErrorText(
    fieldName: RegistrationFieldName,
  ): string | undefined {
    // A message is a field error code, from the schema or from the
    // server (see sendRegistration).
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

  /** Give the id, error marks and form binding of one text input. */
  function getTextInputProps(
    fieldName: Exclude<RegistrationFieldName, ConsentFieldName>,
    hasHint: boolean,
  ) {
    const hasError = getFieldErrorText(fieldName) !== undefined;
    return {
      id: fieldIds[fieldName],
      "aria-invalid": hasError ? true : undefined,
      "aria-describedby": joinDescriptionIds([
        hasHint && getHintId(fieldName),
        hasError && getErrorId(fieldName),
      ]),
      ...register(fieldName),
    };
  }

  /**
   * Render one consent checkbox with its label, its error text and the
   * content under it (the disclaimer block or the privacy link).
   */
  function renderConsentField(
    fieldName: ConsentFieldName,
    belowLabelContent: ReactNode,
  ) {
    const errorText = getFieldErrorText(fieldName);
    return (
      // 4px between the parts of one consent (S-04 design.html).
      <div className="flex flex-col gap-1">
        <div className="flex items-start gap-3 py-0.5">
          <Controller
            control={control}
            name={fieldName}
            render={({ field }) => (
              // A native button carries the id, so the error summary link
              // moves the focus to the visible checkbox; by default Base UI
              // puts the id on its hidden input (CheckboxRoot `rootId`).
              <Checkbox
                id={fieldIds[fieldName]}
                nativeButton
                render={<button type="button" />}
                name={field.name}
                checked={field.value}
                onCheckedChange={(isChecked) => field.onChange(isChecked)}
                onBlur={field.onBlur}
                className="mt-px"
                aria-labelledby={getLabelId(fieldName)}
                aria-invalid={errorText !== undefined ? true : undefined}
                aria-describedby={
                  errorText !== undefined ? getErrorId(fieldName) : undefined
                }
              />
            )}
          />
          {/* Label in text-small with normal weight (S-04 spec.md §3.2),
              in --foreground: design.html gives a checkbox label no
              colour of its own, so it keeps the text colour. */}
          <Label
            id={getLabelId(fieldName)}
            htmlFor={fieldIds[fieldName]}
            className="text-small font-normal text-foreground"
          >
            {translateRegistration(fieldLabelKeys[fieldName])}
          </Label>
        </div>
        {errorText !== undefined && (
          <p
            id={getErrorId(fieldName)}
            className="pl-8 text-small text-destructive"
          >
            {errorText}
          </p>
        )}
        {belowLabelContent}
      </div>
    );
  }

  // Send the checked values. Success opens the code page; field errors
  // from the server go to their fields and the error summary; any other
  // error is shown above the form.
  function sendRegistration(formValues: RegistrationFormValues) {
    const registrationRequest = toRegistrationRequest(formValues);
    createRegistration.mutate(registrationRequest, {
      onSuccess: () => {
        // The code page needs the email, but never in the URL (SCREENS
        // S-04), so it stays in memory.
        rememberRegistrationEmail(registrationRequest.email);
        router.push("/verify-code");
      },
      onError: (error) => {
        const serverFieldErrors = getRegistrationFieldErrors(error);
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

  // Count failed submits, so the effect above moves the focus each time.
  function showErrorSummary() {
    setFailedSubmitCount((previousCount) => previousCount + 1);
  }

  // The errors for the summary, in the order of the form.
  const errorSummaryItems = registrationFieldNames.flatMap((fieldName) => {
    const errorText = getFieldErrorText(fieldName);
    return errorText === undefined ? [] : [{ fieldName, errorText }];
  });

  return (
    // 16px between the blocks of the page (S-04 spec.md §3.2).
    <div className="flex flex-col gap-4">
      <h1 className="text-h1 text-foreground">
        {translateRegistration("title")}
      </h1>

      {/* Error summary after a failed submit, with a link to each field
          (UI_DESIGN §11). It can take the focus, but not by Tab. */}
      {failedSubmitCount > 0 && errorSummaryItems.length > 0 && (
        <ErrorSummary
          ref={errorSummaryRef}
          title={translateRegistration("errorSummaryTitle")}
          items={errorSummaryItems.map(({ fieldName, errorText }) => ({
            targetId: fieldIds[fieldName],
            text: translateRegistration("errorSummaryItem", {
              fieldLabel: translateRegistration(fieldLabelKeys[fieldName]),
              errorText,
            }),
          }))}
        />
      )}

      {/* A possible existing account: a general hint that never shows
          an email (PRD A-07). It can take the focus, but not by Tab. */}
      {accountResultCode === "possible_existing_account" && (
        <Alert variant="info" ref={resultAlertRef} tabIndex={-1}>
          <AlertTitle>
            {translateRegistration("possibleExistingAccountTitle")}
          </AlertTitle>
          <AlertDescription>
            <p>{translateRegistration("possibleExistingAccountText")}</p>
            {/* 14px, 500, in the info colour (S-04 spec.md §3.2). */}
            <p className="flex flex-wrap gap-x-4 gap-y-1">
              <Link href="/login" className="font-medium text-info">
                {translateRegistration("loginLink")}
              </Link>
              <Link href="/reset-password" className="font-medium text-info">
                {translateRegistration("resetPasswordLink")}
              </Link>
            </p>
          </AlertDescription>
        </Alert>
      )}

      {/* A deleted account: the offer to reactivate it (PRD A-10). It can
          take the focus, but not by Tab. */}
      {accountResultCode === "reactivation_available" && (
        <Alert variant="info" ref={resultAlertRef} tabIndex={-1}>
          <AlertTitle>
            {translateRegistration("reactivationAvailableTitle")}
          </AlertTitle>
          <AlertDescription>
            <p>{translateRegistration("reactivationAvailableText")}</p>
            <Link
              href="/reactivate"
              className={cn(
                buttonVariants({ variant: "secondary", size: "sm" }),
                "no-underline",
              )}
            >
              {translateRegistration("reactivateAccountButton")}
            </Link>
          </AlertDescription>
        </Alert>
      )}

      {/* Every other API error shows the text for its code (RULES §5);
          field errors from the server are shown at their fields. */}
      {createRegistration.isError &&
        accountResultCode === null &&
        getRegistrationFieldErrors(createRegistration.error).length === 0 && (
          <Alert variant="error">
            <AlertTitle>{translateRegistration("apiErrorTitle")}</AlertTitle>
            <AlertDescription>
              {getApiErrorText(createRegistration.error)}
            </AlertDescription>
          </Alert>
        )}

      <form
        noValidate
        onSubmit={handleSubmit(sendRegistration, showErrorSummary)}
        className="flex flex-col gap-4"
      >
        <FieldFrame
          fieldName="email"
          labelText={translateRegistration("emailLabel")}
          errorText={getFieldErrorText("email")}
        >
          <Input
            type="email"
            autoComplete="email"
            {...getTextInputProps("email", false)}
          />
        </FieldFrame>

        {/* First name and last name share one row on desktop
            (SCREENS S-04). */}
        <div className="grid gap-4 md:grid-cols-2">
          <FieldFrame
            fieldName="firstName"
            labelText={translateRegistration("firstNameLabel")}
            errorText={getFieldErrorText("firstName")}
          >
            <Input
              type="text"
              autoComplete="given-name"
              {...getTextInputProps("firstName", false)}
            />
          </FieldFrame>
          <FieldFrame
            fieldName="lastName"
            labelText={translateRegistration("lastNameLabel")}
            errorText={getFieldErrorText("lastName")}
          >
            <Input
              type="text"
              autoComplete="family-name"
              {...getTextInputProps("lastName", false)}
            />
          </FieldFrame>
        </div>

        <FieldFrame
          fieldName="dateOfBirth"
          labelText={translateRegistration("dateOfBirthLabel")}
          hintText={translateRegistration("dateOfBirthHint")}
          errorText={getFieldErrorText("dateOfBirth")}
        >
          <Input type="text" {...getTextInputProps("dateOfBirth", true)} />
        </FieldFrame>

        <FieldFrame
          fieldName="password"
          labelText={translateRegistration("passwordLabel")}
          hintText={translateRegistration("passwordHint")}
          errorText={getFieldErrorText("password")}
        >
          {/* The button shows or hides the password (UI_DESIGN §11). */}
          <div className="relative">
            <Input
              type={isPasswordVisible ? "text" : "password"}
              autoComplete="new-password"
              className="pr-12"
              {...getTextInputProps("password", true)}
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="absolute inset-y-0 right-0.5 my-auto"
              aria-label={
                isPasswordVisible
                  ? translateRegistration("hidePassword")
                  : translateRegistration("showPassword")
              }
              onClick={() =>
                setIsPasswordVisible((wasVisible) => !wasVisible)
              }
            >
              {isPasswordVisible ? (
                <EyeOff aria-hidden="true" />
              ) : (
                <Eye aria-hidden="true" />
              )}
            </Button>
          </div>
        </FieldFrame>

        {/* The two consents, 8px apart (S-04 spec.md §3.2). */}
        <div className="flex flex-col gap-2">
          {renderConsentField(
            "disclaimerAccepted",
            // The full disclaimer, opened on request (PRD §10), indented
            // under the label. The summary keeps the global focus ring and
            // is 44px high on touch screens (DESIGN_HANDOFF §5).
            <details className="group ml-8">
              <summary className="inline-flex min-h-8 cursor-pointer list-none items-center gap-1.5 rounded-[4px] text-small font-medium text-primary hover:text-primary-hover pointer-coarse:min-h-11 [&::-webkit-details-marker]:hidden">
                <ChevronRight
                  aria-hidden="true"
                  className="size-4 shrink-0 transition-transform duration-(--duration-base) ease-enter group-open:rotate-90 motion-reduce:transition-none"
                />
                {translateRegistration("disclaimerToggle")}
              </summary>
              <div className="mt-1.5 flex flex-col gap-1.5 rounded-alert bg-muted px-3.5 py-3 text-small text-foreground">
                {disclaimerTextKeys.map((disclaimerTextKey) => (
                  <p key={disclaimerTextKey}>
                    {translateRegistration(disclaimerTextKey)}
                  </p>
                ))}
              </div>
            </details>,
          )}
          {renderConsentField(
            "privacyTermsAccepted",
            // A new tab keeps the typed values of this form.
            <Link
              href="/legal/datenschutz"
              target="_blank"
              rel="noopener noreferrer"
              className={cn(
                "ml-8 inline-flex items-center gap-1.5 self-start text-small",
                linkClassName,
              )}
            >
              {translateRegistration("privacyTermsLink")}
              <ExternalLink aria-hidden="true" className="size-3.5 shrink-0" />
            </Link>,
          )}
        </div>

        {/* While the request runs, the button shows a spinner and blocks
            a second submit (UI_DESIGN §11). The arrow after the text (S-04
            spec.md §3.2) gives way to the spinner, which stays after the
            text (MEMORY D-247). */}
        <Button
          type="submit"
          size="lg"
          className="w-full"
          isLoading={createRegistration.isPending}
        >
          {translateRegistration("submit")}
          {!createRegistration.isPending && (
            <ArrowRight aria-hidden="true" data-icon="inline-end" />
          )}
        </Button>
      </form>

      <p className="text-small text-foreground">
        {translateRegistration("loginPrompt")}{" "}
        <Link href="/login" className={linkClassName}>
          {translateRegistration("loginLink")}
        </Link>
      </p>
    </div>
  );
}
