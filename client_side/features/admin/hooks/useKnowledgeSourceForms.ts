/**
 * Hook with the open and close logic of the forms on the admin source page
 * (SCREENS S-18; MEMORY D-326): which form is open, what the status text
 * says after it closed, and where the focus goes then.
 *
 * The state changes only from clicks, never during render. A form is on the
 * page only while it is open, so it leaves with its typed values (MEMORY
 * D-237).
 */
import { useState } from "react";

import type { KnowledgeSource } from "@/features/admin/knowledge-source-types";
import { useFormCloseStatus } from "@/lib/useFormCloseStatus";

/** The id of the page title; it takes the focus when a button is gone. */
export const knowledgeSourcesTitleId = "knowledge-sources-title";

/** The id of the button that opens the form for a new source. */
export const newKnowledgeSourceButtonId = "knowledge-source-new";

/** Give the id of the Edit button of one source. */
export function getEditSourceButtonId(knowledgeSourceId: string): string {
  return `knowledge-source-edit-${knowledgeSourceId}`;
}

/** Give the id of the Replace file button of one source. */
export function getReplaceFileButtonId(knowledgeSourceId: string): string {
  return `knowledge-source-replace-file-${knowledgeSourceId}`;
}

/**
 * Which form is open. The change forms get the source as it was when they
 * opened, so a new list from the server never changes an open form.
 */
export type KnowledgeSourceFormState =
  | { mode: "closed" }
  | { mode: "create" }
  | { mode: "edit"; source: KnowledgeSource }
  | { mode: "replaceFile"; source: KnowledgeSource };

/** How a form closed. */
export type KnowledgeSourceFormCloseResult =
  | "created"
  | "saved"
  | "fileReplaced"
  | "unchanged"
  | "cancelled";

/**
 * Called once when a form is done, with the title of the source for the
 * status text.
 */
export type KnowledgeSourceFormCloseHandler = (
  closeResult: KnowledgeSourceFormCloseResult,
  sourceTitle?: string,
) => void;

/** Give the id of the button that opened a form. */
function getOpenerButtonId(formState: KnowledgeSourceFormState): string {
  switch (formState.mode) {
    case "edit":
      return getEditSourceButtonId(formState.source.id);
    case "replaceFile":
      return getReplaceFileButtonId(formState.source.id);
    default:
      return newKnowledgeSourceButtonId;
  }
}

/**
 * Give the state of the forms.
 *
 * @returns `formState`, `closeResult` and `closedSourceTitle` for the status
 *   text, and the functions `openForm` and `closeForm`.
 */
export function useKnowledgeSourceForms() {
  const [formState, setFormState] = useState<KnowledgeSourceFormState>({
    mode: "closed",
  });
  const [closedSourceTitle, setClosedSourceTitle] = useState("");
  const { closeResult, showCloseResult, clearCloseResult } =
    useFormCloseStatus<KnowledgeSourceFormCloseResult>();

  /** Open a form; an old status text goes away. */
  function openForm(newFormState: KnowledgeSourceFormState) {
    clearCloseResult();
    setFormState(newFormState);
  }

  // After the close the focus goes back to the opening button. A filter or
  // another admin can have removed its card; then the page title takes it.
  const closeForm: KnowledgeSourceFormCloseHandler = (
    formCloseResult,
    sourceTitle = "",
  ) => {
    const openerButtonId = getOpenerButtonId(formState);
    setFormState({ mode: "closed" });
    setClosedSourceTitle(sourceTitle);
    showCloseResult(
      formCloseResult,
      () =>
        document.getElementById(openerButtonId) ??
        document.getElementById(knowledgeSourcesTitleId),
    );
  };

  return { formState, closeResult, closedSourceTitle, openForm, closeForm };
}
