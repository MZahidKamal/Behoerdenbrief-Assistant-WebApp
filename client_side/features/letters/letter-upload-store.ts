/**
 * The chosen files of a new letter (SCREENS S-10; PRD U-01 to U-09). They
 * are only in the memory of this tab: never in a browser storage, a log or
 * an error report (SECURITY §12, §15).
 *
 * The store is outside React on purpose. Next.js keeps pages that the user
 * left and does not run their effects, so a page could not delete the files
 * at logout. The store can (`registerSessionDataCleanup`).
 */
import {
  readLetterFileType,
  type LetterFileType,
} from "@/features/letters/letter-file-type";
import { registerSessionDataCleanup } from "@/lib/session-data-cleanup";

/** The most files of one letter (SECURITY §8). */
export const maximumLetterFiles = 10;

/** The largest single file: 10 MB, counted like the server (SECURITY §8). */
export const maximumLetterFileBytes = 10 * 1024 * 1024;

/** One file of the list. */
export type LetterFileEntry = {
  /** Names the entry while its place in the list changes. */
  id: string;
  /** The file as the user chose it. */
  file: File;
  /** The type that the first bytes show. */
  fileType: LetterFileType;
  /** The address of the picture in the memory; null for a PDF. */
  previewUrl: string | null;
};

/** Why a file did not come into the list. */
export type LetterFileRefusalReason =
  | "empty"
  | "tooLarge"
  | "tooManyFiles"
  | "unreadable"
  | "unsupportedType";

/** A chosen file that did not come into the list. */
export type RefusedLetterFile = {
  fileName: string;
  reason: LetterFileRefusalReason;
};

/** What the upload page shows. */
export type LetterUploadState = {
  /** The files in the order of the letter. */
  entries: readonly LetterFileEntry[];
  /** The refused files of the last choice. */
  refusedFiles: readonly RefusedLetterFile[];
  /** Counts the choices, so the same message is read out again. */
  choiceCount: number;
};

/** The state without any file. */
export const emptyLetterUploadState: LetterUploadState = {
  entries: [],
  refusedFiles: [],
  choiceCount: 0,
};

/** The type of a file that is allowed, or the reason against it. */
type LetterFileCheck =
  | { fileType: LetterFileType; reason: null }
  | { fileType: null; reason: LetterFileRefusalReason };

/** Check one file by itself, before it comes into the list. */
async function checkLetterFile(file: File): Promise<LetterFileCheck> {
  if (file.size === 0) {
    return { fileType: null, reason: "empty" };
  }

  let fileType: LetterFileType | null;
  try {
    fileType = await readLetterFileType(file);
  } catch {
    // For example a folder, or a file that was deleted meanwhile. The error
    // is not logged, because it could name the file.
    return { fileType: null, reason: "unreadable" };
  }
  if (fileType === null) {
    return { fileType: null, reason: "unsupportedType" };
  }

  // JPEG and PNG get smaller before they are sent, so their size is checked
  // only then.
  const isSentUnchanged =
    fileType === "image/heic" || fileType === "application/pdf";
  if (isSentUnchanged && file.size > maximumLetterFileBytes) {
    return { fileType: null, reason: "tooLarge" };
  }
  return { fileType, reason: null };
}

/**
 * Create a store for the files of one new letter. The app uses the one
 * `letterUploadStore`; tests create their own.
 *
 * @returns The functions to read, watch and change the list.
 */
export function createLetterUploadStore() {
  let state = emptyLetterUploadState;
  let nextEntryNumber = 1;
  // Goes up when everything is deleted. A step that started before then
  // finds another number and stops.
  let sessionNumber = 0;
  const listeners = new Set<() => void>();

  function changeState(changedFields: Partial<LetterUploadState>): void {
    state = { ...state, ...changedFields };
    for (const listener of listeners) {
      listener();
    }
  }

  function releasePreview({ previewUrl }: LetterFileEntry): void {
    if (previewUrl !== null) {
      URL.revokeObjectURL(previewUrl);
    }
  }

  return {
    /** Give the state of now. */
    getState: (): LetterUploadState => state,

    /** Call a function after each change; gives a function to stop it. */
    subscribe(listener: () => void): () => void {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },

    /**
     * Check files and put the good ones at the end of the list. A wrong file
     * does not stop the others.
     *
     * @param files - The chosen or dropped files.
     * @returns How many files are new in the list.
     */
    async addFiles(files: readonly File[]): Promise<number> {
      if (files.length === 0) {
        return 0;
      }
      const startedSessionNumber = sessionNumber;
      const fileChecks = await Promise.all(files.map(checkLetterFile));
      if (startedSessionNumber !== sessionNumber) {
        return 0;
      }

      // The places are counted only now, because another choice could have
      // filled the list while the files were read.
      const newEntries: LetterFileEntry[] = [];
      const refusedFiles: RefusedLetterFile[] = [];
      files.forEach((file, index) => {
        const { fileType, reason } = fileChecks[index];
        if (fileType === null) {
          refusedFiles.push({ fileName: file.name, reason });
        } else if (
          state.entries.length + newEntries.length >=
          maximumLetterFiles
        ) {
          refusedFiles.push({ fileName: file.name, reason: "tooManyFiles" });
        } else {
          newEntries.push({
            id: `letter-file-${nextEntryNumber}`,
            file,
            fileType,
            previewUrl:
              fileType === "application/pdf" ? null : URL.createObjectURL(file),
          });
          nextEntryNumber += 1;
        }
      });
      changeState({
        entries: [...state.entries, ...newEntries],
        refusedFiles,
        choiceCount: state.choiceCount + 1,
      });
      return newEntries.length;
    },

    /**
     * Move a file one place up or down. At the end of the list, nothing
     * changes.
     *
     * @param entryId - The id of the entry.
     * @param direction - Up is nearer to the first page.
     */
    moveEntry(entryId: string, direction: "up" | "down"): void {
      const oldIndex = state.entries.findIndex(({ id }) => id === entryId);
      const newIndex = direction === "up" ? oldIndex - 1 : oldIndex + 1;
      if (oldIndex < 0 || newIndex < 0 || newIndex >= state.entries.length) {
        return;
      }
      const entries = [...state.entries];
      [entries[oldIndex], entries[newIndex]] = [
        entries[newIndex],
        entries[oldIndex],
      ];
      changeState({ entries });
    },

    /**
     * Take a file out of the list and out of the memory.
     *
     * @param entryId - The id of the entry.
     */
    removeEntry(entryId: string): void {
      const removedEntry = state.entries.find(({ id }) => id === entryId);
      if (removedEntry === undefined) {
        return;
      }
      releasePreview(removedEntry);
      changeState({
        entries: state.entries.filter(({ id }) => id !== entryId),
      });
    },

    /** Delete all files, their pictures and every message about them. */
    clear(): void {
      sessionNumber += 1;
      state.entries.forEach(releasePreview);
      changeState(emptyLetterUploadState);
    },
  };
}

/** The type of the store. */
export type LetterUploadStore = ReturnType<typeof createLetterUploadStore>;

/** The store of the app: the one new letter of this tab. */
export const letterUploadStore = createLetterUploadStore();

// A logout, an ended session or another user removes all files at once.
registerSessionDataCleanup(letterUploadStore.clear);
