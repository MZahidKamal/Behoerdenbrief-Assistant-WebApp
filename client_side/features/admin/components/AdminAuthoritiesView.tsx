"use client";

/**
 * The content of the admin authorities page (SCREENS S-17; PRD AD-01): the
 * list of authorities, the form to add or edit one, and the buttons to
 * activate and deactivate. The page is built design-independent from Design
 * System v1.1 parts (cards, a checkbox, an inline form, one input for each
 * other name); the Switch, the Sheet, the tag input and the table come with
 * the S-17 design.
 *
 * The edit state comes only from clicks, never from render. The form is on
 * the page only while it is open, so Save and Cancel remove it with its
 * typed values (MEMORY D-237).
 */
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import {
  AuthorityForm,
  type AuthorityFormCloseResult,
} from "@/features/admin/components/AuthorityForm";
import {
  AuthorityList,
  getEditButtonId,
  getToggleButtonId,
} from "@/features/admin/components/AuthorityList";
import type { AdminAuthority } from "@/features/admin/authority-types";
import { useAdminAuthorities } from "@/features/admin/hooks/useAdminAuthorities";
import { useChangeAuthority } from "@/features/admin/hooks/useChangeAuthority";
import { useApiErrorText } from "@/lib/api";
import { retryAndMoveFocus } from "@/lib/retry-focus";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";
import { useFormCloseStatus } from "@/lib/useFormCloseStatus";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

// The id of the button that opens the form for a new authority.
const newButtonId = "authority-new";

// The ids of the page title and of the button that loads the list again;
// the title takes the focus when the button vanishes.
const titleId = "authorities-title";
const retryButtonId = "authorities-retry";

// What the status text tells: a form closed, or a status was switched.
type AuthorityStatusResult =
  | AuthorityFormCloseResult
  | "activated"
  | "deactivated";

// The status text after a form closed or a status was switched; a Cancel
// needs no text.
const statusTextKeys = {
  created: "createdText",
  saved: "savedText",
  unchanged: "noChangesText",
  cancelled: undefined,
  activated: "activatedText",
  deactivated: "deactivatedText",
} as const satisfies Record<
  AuthorityStatusResult,
  | "createdText"
  | "savedText"
  | "noChangesText"
  | "activatedText"
  | "deactivatedText"
  | undefined
>;

// Which form is open: none, the one for a new authority, or the edit form of
// one authority (the authority as it was when the form opened).
type FormState =
  | { mode: "closed" }
  | { mode: "create" }
  | { mode: "edit"; authority: AdminAuthority };

/**
 * The authorities page content. It shows only after AdminRouteGuard let
 * the admin in, so the list is normally known; until then it shows a
 * loading text.
 *
 * @returns The title, the texts, the list and the form.
 */
export function AdminAuthoritiesView() {
  const translateAuthorities = useTranslations("adminAuthorities");
  const getApiErrorText = useApiErrorText();
  const authorityListQuery = useAdminAuthorities();
  const {
    error: listError,
    isRequestRunning: isListLoading,
    errorCount: listErrorCount,
  } = useQueryErrorWithRetry(authorityListQuery);
  // The Activate and Deactivate buttons; the form has its own mutations.
  const changeAuthority = useChangeAuthority();
  const [formState, setFormState] = useState<FormState>({ mode: "closed" });
  // The name for the status text, kept with the last result.
  const [statusAuthorityName, setStatusAuthorityName] = useState("");
  // After each close the focus goes back to the button that opened the form
  // or switched the status, and the status text clears itself after a while.
  const { closeResult, showCloseResult, clearCloseResult } =
    useFormCloseStatus<AuthorityStatusResult>();

  const authorityList = authorityListQuery.data;
  if (authorityList === undefined) {
    return <LoadingText text={translateAuthorities("loadingText")} />;
  }

  // Open a form; an old status text and an old error go away.
  function openForm(newFormState: FormState) {
    clearCloseResult();
    changeAuthority.reset();
    setFormState(newFormState);
  }

  // Close the form, keep how it closed for the status text, and bring the
  // focus back to the button that opened it.
  function closeForm(
    formCloseResult: AuthorityFormCloseResult,
    savedAuthority: AdminAuthority | null,
  ) {
    const openerButtonId =
      formState.mode === "edit" ? getEditButtonId(formState.authority.id) : newButtonId;
    setFormState({ mode: "closed" });
    setStatusAuthorityName(savedAuthority?.display_name ?? "");
    showCloseResult(formCloseResult, () =>
      document.getElementById(openerButtonId),
    );
  }

  // Activate or deactivate with one request; the focus stays on the button.
  function toggleActive(authority: AdminAuthority) {
    clearCloseResult();
    changeAuthority.mutate(
      { authorityId: authority.id, changes: { is_active: !authority.is_active } },
      {
        onSuccess: (savedAuthority) => {
          setStatusAuthorityName(savedAuthority.display_name);
          showCloseResult(
            savedAuthority.is_active ? "activated" : "deactivated",
            () => document.getElementById(getToggleButtonId(savedAuthority.id)),
          );
        },
      },
    );
  }

  const statusTextKey =
    closeResult === null ? undefined : statusTextKeys[closeResult];
  const toggleError = changeAuthority.error;
  // A 401 or a deleted account ends the session in ExpiredSessionHandler,
  // which loads the login page, so these errors get no alert here.
  const isToggleErrorShown =
    toggleError !== null &&
    !isEndedSessionError(toggleError) &&
    !isAccountDeletedError(toggleError);

  // The shown list is an old one, because it could not be loaded again. A
  // refusal closes the whole page in AdminRouteGuard (MEMORY D-327).
  const listErrorAlert = listError !== null && (
    <div className="flex flex-col items-start gap-4">
      {/* A new element for each error, so a screen reader also reads the
          same error a second time. */}
      <Alert key={listErrorCount} variant="error">
        <AlertTitle>{translateAuthorities("listErrorTitle")}</AlertTitle>
        <AlertDescription>{getApiErrorText(listError)}</AlertDescription>
      </Alert>
      <Button
        id={retryButtonId}
        type="button"
        variant="outline"
        isLoading={isListLoading}
        onClick={() =>
          void retryAndMoveFocus(
            authorityListQuery.refetch,
            retryButtonId,
            titleId,
          )
        }
      >
        {translateAuthorities("retryButton")}
      </Button>
    </div>
  );

  return (
    <div className="flex flex-col gap-6">
      <h1 id={titleId} tabIndex={-1} className="text-h1 text-foreground">
        {translateAuthorities("title")}
      </h1>
      <div className="flex flex-col gap-2">
        <p className="text-body text-foreground">
          {translateAuthorities("introText")}
        </p>
        <p className="text-body text-foreground">
          {translateAuthorities("noDeleteText")}
        </p>
      </div>

      {/* The result of the last close or switch; screen readers read it out. */}
      <p role="status" className="text-body text-foreground">
        {statusTextKey === undefined
          ? ""
          : translateAuthorities(statusTextKey, { name: statusAuthorityName })}
      </p>

      {formState.mode === "closed" ? (
        <>
          <Button
            id={newButtonId}
            type="button"
            className="self-start"
            onClick={() => {
              openForm({ mode: "create" });
            }}
          >
            {translateAuthorities("newButton")}
          </Button>

          {isToggleErrorShown && (
            <Alert variant="error">
              <AlertTitle>{translateAuthorities("toggleErrorTitle")}</AlertTitle>
              <AlertDescription>{getApiErrorText(toggleError)}</AlertDescription>
            </Alert>
          )}

          {listErrorAlert}

          {authorityList.items.length === 0 ? (
            <p className="text-body text-foreground">
              {translateAuthorities("emptyText")}
            </p>
          ) : (
            <AuthorityList
              authorities={authorityList.items}
              savingAuthorityId={
                changeAuthority.isPending
                  ? changeAuthority.variables.authorityId
                  : null
              }
              onEdit={(authority) => {
                openForm({ mode: "edit", authority });
              }}
              onToggleActive={toggleActive}
            />
          )}
        </>
      ) : (
        <>
          <AuthorityForm
            authority={formState.mode === "edit" ? formState.authority : null}
            onClosed={closeForm}
          />
          {/* Below the form, so its fields do not move while the admin
              types. */}
          {listErrorAlert}
        </>
      )}
    </div>
  );
}
