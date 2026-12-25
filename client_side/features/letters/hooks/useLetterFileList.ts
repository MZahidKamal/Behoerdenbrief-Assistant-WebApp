/**
 * Hook with the actions of the file list on the upload page (SCREENS S-10):
 * it changes the store, moves the focus to a useful place and tells what a
 * screen reader reads out (UI_DESIGN §12).
 */
import { useState, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";

import {
  pictureSides,
  type PictureCut,
} from "@/features/letters/letter-picture-edit";
import {
  emptyLetterUploadState,
  letterUploadStore,
  type LetterUploadState,
} from "@/features/letters/letter-upload-store";

/** The id of the list title; it takes the focus when the list is empty. */
export const letterFileListTitleId = "letter-file-list-title";

/** The buttons of one file. */
export type LetterFileControl =
  | "up"
  | "down"
  | "remove"
  | "rotate"
  | "cut"
  | "takeAgain"
  | "chooseAnother";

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
  textKey:
    | "addedStatus"
    | "cutStatus"
    | "movedStatus"
    | "removedStatus"
    | "replacedStatus"
    | "rotatedStatus"
    | "wholePictureStatus";
  /** The new files; only for "addedStatus". */
  count: number;
  /** The place of the file; not for "addedStatus" and "removedStatus". */
  number: number;
  /** All files of the list. */
  total: number;
};

/** Give the place of a file in the list; the first is 0, -1 means gone. */
function getFileIndex(entryId: string): number {
  return letterUploadStore
    .getState()
    .entries.findIndex(({ id }) => id === entryId);
}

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
 * @returns The last change and the actions.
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
      const newIndex = getFileIndex(entryId) + (direction === "up" ? -1 : 1);
      // The page must show the new order before the focus can move.
      flushSync(() => {
        letterUploadStore.moveEntry(entryId, newIndex);
      });
      announceChange("movedStatus", { number: newIndex + 1 });

      // At the end of the list this button is off; the other one is not.
      const isUpButtonOff = newIndex === 0;
      const isDownButtonOff =
        newIndex === letterUploadStore.getState().entries.length - 1;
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

    /** Put a dragged file into its new place; the focus stays. */
    dropFile(entryId: string, newIndex: number): void {
      const oldIndex = getFileIndex(entryId);
      letterUploadStore.moveEntry(entryId, newIndex);
      // Nothing is read out when the file came back to its old place, or
      // when the letter was sent or deleted during the drag.
      if (getFileIndex(entryId) !== oldIndex) {
        announceChange("movedStatus", { number: newIndex + 1 });
      }
    },

    /** Turn a photo to the right; the focus stays on the button. */
    rotateFile(entryId: string): void {
      letterUploadStore.rotateEntry(entryId);
      announceChange("rotatedStatus", { number: getFileIndex(entryId) + 1 });
    },

    /** Cut a photo, or give the whole one back with an empty cut. */
    cutFile(entryId: string, cut: PictureCut): void {
      letterUploadStore.cutEntry(entryId, cut);
      announceChange(
        pictureSides.some((side) => cut[side] > 0)
          ? "cutStatus"
          : "wholePictureStatus",
        { number: getFileIndex(entryId) + 1 },
      );
    },

    /** Put another file in the place of one; a refused one changes nothing. */
    async replaceFile(entryId: string, file: File): Promise<void> {
      if (await letterUploadStore.replaceEntry(entryId, file)) {
        announceChange("replacedStatus", { number: getFileIndex(entryId) + 1 });
      }
    },

    /** Remove a file; the focus goes to the file that takes its place. */
    removeFile(entryId: string): void {
      const removedIndex = getFileIndex(entryId);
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

/** The changes of files that are already in the list. */
export type LetterFileListActions = Omit<
  ReturnType<typeof useLetterFileList>,
  "lastChange" | "addFiles"
>;
