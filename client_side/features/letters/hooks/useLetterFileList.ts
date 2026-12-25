/**
 * Hook with the actions of the file list on the upload page (SCREENS S-10):
 * it changes the store, moves the focus to a useful place and tells what a
 * screen reader reads out (UI_DESIGN §12).
 */
import { useState, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";

import {
  emptyLetterUploadState,
  letterUploadStore,
  type LetterUploadState,
} from "@/features/letters/letter-upload-store";

/** The id of the list title; it takes the focus when the list is empty. */
export const letterFileListTitleId = "letter-file-list-title";

/** The buttons of one file. */
export type LetterFileControl = "up" | "down" | "remove";

/**
 * Give the id of a button in the list.
 *
 * @param entryId - The id of the entry.
 * @param control - Which button.
 * @returns The id of the element.
 */
export function getLetterFileControlId(
  entryId: string,
  control: LetterFileControl,
): string {
  return `${entryId}-${control}`;
}

/** A change of the list that is read out. It never holds a file name. */
export type LetterFileListChange = {
  /** Another number for each change, so an equal text is read again. */
  changeNumber: number;
  /** The key of the text in the `letterUpload` messages. */
  textKey: "addedStatus" | "movedStatus" | "removedStatus";
  /** The new files; only for "addedStatus". */
  count: number;
  /** The new place of the file; only for "movedStatus". */
  number: number;
  /** All files of the list. */
  total: number;
};

/**
 * Give the state of the new letter. The component renders again after each
 * change.
 *
 * @returns The state of the store.
 */
export function useLetterUploadState(): LetterUploadState {
  return useSyncExternalStore(
    letterUploadStore.subscribe,
    letterUploadStore.getState,
    () => emptyLetterUploadState,
  );
}

/**
 * Give the actions of the file list and the last change to read out.
 *
 * @returns The last change and the three actions.
 */
export function useLetterFileList() {
  const [lastChange, setLastChange] = useState<LetterFileListChange | null>(
    null,
  );

  function announceChange(
    textKey: LetterFileListChange["textKey"],
    values: { count?: number; number?: number } = {},
  ): void {
    setLastChange((previousChange) => ({
      changeNumber: (previousChange?.changeNumber ?? 0) + 1,
      textKey,
      count: values.count ?? 0,
      number: values.number ?? 0,
      total: letterUploadStore.getState().entries.length,
    }));
  }

  return {
    lastChange,

    /** Check the files and add the good ones; the focus stays. */
    async addFiles(files: File[]): Promise<void> {
      const addedFileCount = await letterUploadStore.addFiles(files);
      if (addedFileCount > 0) {
        announceChange("addedStatus", { count: addedFileCount });
      }
    },

    /** Move a file; the focus stays on its button. */
    moveFile(entryId: string, direction: "up" | "down"): void {
      // The page must show the new order before the focus can move.
      flushSync(() => {
        letterUploadStore.moveEntry(entryId, direction);
      });
      const { entries } = letterUploadStore.getState();
      const newIndex = entries.findIndex(({ id }) => id === entryId);
      announceChange("movedStatus", { number: newIndex + 1 });

      // At the end of the list this button is off; the other one is not.
      const isUpButtonOff = newIndex === 0;
      const isDownButtonOff = newIndex === entries.length - 1;
      let focusedControl: LetterFileControl = direction;
      if (direction === "up" && isUpButtonOff) {
        focusedControl = "down";
      } else if (direction === "down" && isDownButtonOff) {
        focusedControl = "up";
      }
      document
        .getElementById(getLetterFileControlId(entryId, focusedControl))
        ?.focus();
    },

    /** Remove a file; the focus goes to the file that takes its place. */
    removeFile(entryId: string): void {
      const removedIndex = letterUploadStore
        .getState()
        .entries.findIndex(({ id }) => id === entryId);
      flushSync(() => {
        letterUploadStore.removeEntry(entryId);
      });
      announceChange("removedStatus");

      const { entries } = letterUploadStore.getState();
      const nextEntry = entries[Math.min(removedIndex, entries.length - 1)];
      document
        .getElementById(
          nextEntry === undefined
            ? letterFileListTitleId
            : getLetterFileControlId(nextEntry.id, "remove"),
        )
        ?.focus();
    },
  };
}
