/**
 * Hook with the two actions of a source card that have no form (SCREENS
 * S-18; PRD AD-05): read a source again with one click, and delete it after a
 * question. It keeps which request runs, its error, and where the focus goes.
 *
 * Each action has a guard in a ref, because a state changes only with the
 * next render: a second click before that sends nothing.
 */
import { useRef, useState } from "react";

import {
  getDeleteButtonId,
  knowledgeSourcesTitleId,
  type ShowKnowledgeSourceStatus,
} from "@/features/admin/hooks/useKnowledgeSourceForms";
import {
  useDeleteKnowledgeSource,
  useReindexKnowledgeSource,
} from "@/features/admin/hooks/useKnowledgeSourceMutations";
import type { KnowledgeSource } from "@/features/admin/knowledge-source-types";

/** The state of "Index again" for one source. */
export type ReindexState = {
  isRunning: boolean;
  /** Why the last try did not work, or null. */
  error: unknown;
};

/** What the hook needs from the status line of the page. */
type KnowledgeSourceActionsOptions = {
  showStatus: ShowKnowledgeSourceStatus;
  clearStatus: () => void;
};

/** Give the page title, which takes the focus when a button is gone. */
function getPageTitle(): HTMLElement | null {
  return document.getElementById(knowledgeSourcesTitleId);
}

/**
 * Give the actions of the source cards.
 *
 * @param options - See {@link KnowledgeSourceActionsOptions}.
 * @returns For "Index again": `reindexStates` (by source id) and
 *   `reindexSource`. For the deletion: `deleteTarget` (the source that the
 *   dialog was opened for, or null), `isDeleteRunning`, `deleteError`, and
 *   the functions `askToDelete`, `confirmDelete` and `cancelDelete`.
 */
export function useKnowledgeSourceActions({
  showStatus,
  clearStatus,
}: KnowledgeSourceActionsOptions) {
  const reindexMutation = useReindexKnowledgeSource();
  const deleteMutation = useDeleteKnowledgeSource();

  const [reindexStates, setReindexStates] = useState<
    Readonly<Partial<Record<string, ReindexState>>>
  >({});
  const runningReindexIdsRef = useRef(new Set<string>());

  // The dialog keeps its own copy of the source, so a new list from the
  // server never changes what "Delete forever" deletes.
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeSource | null>(
    null,
  );
  const [isDeleteRunning, setIsDeleteRunning] = useState(false);
  const [deleteError, setDeleteError] = useState<unknown>(null);
  const isDeleteRunningRef = useRef(false);

  /** Keep the state of "Index again" for one source. */
  function setReindexState(knowledgeSourceId: string, state: ReindexState) {
    setReindexStates((currentStates) => ({
      ...currentStates,
      [knowledgeSourceId]: state,
    }));
  }

  /** Read a source again. Several sources can run at the same time. */
  async function reindexSource(source: KnowledgeSource): Promise<void> {
    if (runningReindexIdsRef.current.has(source.id)) {
      return;
    }
    runningReindexIdsRef.current.add(source.id);
    clearStatus();
    setReindexState(source.id, { isRunning: true, error: null });
    try {
      const actionEnd = await reindexMutation.mutateAsync(source.id);
      setReindexState(source.id, { isRunning: false, error: null });
      // The button keeps the focus. When its card leaves the list,
      // useFocusAfterCardLeft moves the focus to the page title.
      showStatus(
        actionEnd === "gone" ? "gone" : "reindexed",
        source.title,
        () => null,
      );
    } catch (error) {
      setReindexState(source.id, { isRunning: false, error });
    } finally {
      runningReindexIdsRef.current.delete(source.id);
    }
  }

  /** Open the question for one source. */
  function askToDelete(source: KnowledgeSource) {
    clearStatus();
    setDeleteError(null);
    setDeleteTarget(source);
  }

  /** Close the question without a request, never while one runs. */
  function cancelDelete() {
    if (deleteTarget === null || isDeleteRunningRef.current) {
      return;
    }
    const deleteButtonId = getDeleteButtonId(deleteTarget.id);
    setDeleteTarget(null);
    showStatus(
      "cancelled",
      "",
      () => document.getElementById(deleteButtonId) ?? getPageTitle(),
    );
  }

  /** Delete the source of the question. After an error the question stays. */
  async function confirmDelete(): Promise<void> {
    if (deleteTarget === null || isDeleteRunningRef.current) {
      return;
    }
    isDeleteRunningRef.current = true;
    setIsDeleteRunning(true);
    setDeleteError(null);
    try {
      const actionEnd = await deleteMutation.mutateAsync(deleteTarget.id);
      setDeleteTarget(null);
      showStatus(
        actionEnd === "gone" ? "gone" : "deleted",
        deleteTarget.title,
        getPageTitle,
      );
    } catch (error) {
      setDeleteError(error);
    } finally {
      isDeleteRunningRef.current = false;
      setIsDeleteRunning(false);
    }
  }

  return {
    reindexStates,
    reindexSource,
    deleteTarget,
    isDeleteRunning,
    deleteError,
    askToDelete,
    confirmDelete,
    cancelDelete,
  };
}
