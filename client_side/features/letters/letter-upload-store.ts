/**
 * The chosen files of a new letter and the way they are sent (SCREENS S-10;
 * PRD U-01 to U-09). The files are only in the memory of this tab: never in
 * a browser storage, a log or an error report (SECURITY §12, §15).
 *
 * The store is outside React on purpose. Next.js keeps pages that the user
 * left and does not run their effects, so a page could not delete the files
 * at logout. The store can (`registerSessionDataCleanup`). It is also why
 * another page of the app never stops an upload and never starts a second
 * one: there is one letter and one state for the whole tab.
 */
import {
  readLetterFileType,
  type LetterFileType,
} from "@/features/letters/letter-file-type";
import { prepareLetterFile } from "@/features/letters/letter-picture-drawing";
import { ApiError, UploadResultUnknownError } from "@/lib/api";
import { registerSessionDataCleanup } from "@/lib/session-data-cleanup";

/** The most files of one letter (SECURITY §8). */
export const maximumLetterFiles = 10;

/** The largest single file: 10 MB, counted like the server (SECURITY §8). */
export const maximumLetterFileBytes = 10 * 1024 * 1024;

/**
 * All files together. The server takes 30 MB for the whole request; 64 KB
 * are left for the form around the files (a few hundred bytes for each).
 */
export const maximumLetterBytes = (30 * 1024 - 64) * 1024;

/**
 * The waiting times before each look for the letter after a lost
 * connection. The server saves a letter a few seconds after the last byte.
 */
export const arrivalCheckWaitMilliseconds = [2_000, 3_000, 5_000] as const;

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

/**
 * Where the letter is on its way. The list changes only while `editing`.
 *
 * - `preparing`: the photos are drawn again and the newest letter is read.
 * - `sending`: the files go to the server; only now the user can stop it.
 * - `waitingForAnswer`: all bytes are sent.
 * - `checkingArrival`: the connection was lost; the app looks for the letter.
 * - `arrivalUnknown`: this look failed too; the user can only look again.
 * - `arrived`: the server has the letter.
 */
export type LetterUploadPhase =
  | "editing"
  | "preparing"
  | "sending"
  | "waitingForAnswer"
  | "checkingArrival"
  | "arrivalUnknown"
  | "arrived";

/** Why the letter was not sent. */
export type LetterUploadProblem =
  | {
      kind: "error";
      error: unknown;
      /** The entry that is wrong, or null when it is not one file. */
      entryId: string | null;
    }
  /** The connection was lost and the server has no new letter. */
  | { kind: "notArrived" };

/** What the upload page shows. */
export type LetterUploadState = {
  /** The files in the order of the letter. */
  entries: readonly LetterFileEntry[];
  /** The refused files of the last choice. */
  refusedFiles: readonly RefusedLetterFile[];
  /** Counts the choices, so the same message is read out again. */
  choiceCount: number;
  /** True while chosen files are checked. */
  isReadingFiles: boolean;
  phase: LetterUploadPhase;
  /** The sent part in percent, while `sending`. */
  sentPercent: number;
  /** True when the user stopped the last upload. */
  isStoppedByUser: boolean;
  /** Why the last try failed, or null. */
  problem: LetterUploadProblem | null;
  /** Counts the problems, so the same message is read out again. */
  problemCount: number;
  /** The number of the letter that arrived, or null. */
  arrivedTransactionNumber: string | null;
};

/** The state without any file. */
export const emptyLetterUploadState: LetterUploadState = {
  entries: [],
  refusedFiles: [],
  choiceCount: 0,
  isReadingFiles: false,
  phase: "editing",
  sentPercent: 0,
  isStoppedByUser: false,
  problem: null,
  problemCount: 0,
  arrivedTransactionNumber: null,
};

/** The parts of a letter that tell whether it is new. */
export type NewestLetter = {
  id: string;
  transaction_number: string;
  created_at: string;
};

/** What the store needs from the server (letter-connection.ts). */
export type LetterConnection = {
  /** Read the newest letter of the user, or null without any letter. */
  readNewestLetter: () => Promise<NewestLetter | null>;
  /** Send the files as one letter. */
  uploadFiles: (
    files: readonly Blob[],
    events: {
      signal: AbortSignal;
      onProgress: (sentPart: number) => void;
      onBodySent: () => void;
    },
  ) => Promise<{ transaction_number: string }>;
  /** Called once when the letter has arrived. */
  onArrived: () => void;
};

// The phases with a running step. Closing the tab would end it.
const runningPhases: readonly LetterUploadPhase[] = [
  "preparing",
  "sending",
  "waitingForAnswer",
  "checkingArrival",
];

/** Build an error of a check in the browser with a code of the server. */
function createBrowserCheckError(code: string): ApiError {
  return new ApiError({
    status: 0,
    code,
    title: "The files cannot be sent.",
    detail: null,
    instance: null,
    fieldErrors: [],
  });
}

/**
 * Tell whether the server could have the letter in spite of an error. An
 * answer of the API is clear. A lost connection, an error page of a server
 * in between and a crash are not.
 */
function isResultUnknown(error: unknown): boolean {
  if (error instanceof UploadResultUnknownError) {
    return true;
  }
  if (!(error instanceof ApiError)) {
    return true;
  }
  const isAnswerOfApi =
    error.code !== "unexpected_response" && error.code !== "internal_error";
  const isRefusal = error.status >= 400 && error.status < 500;
  return !isAnswerOfApi && !isRefusal;
}

/**
 * Tell whether the newest letter came after the one from before. Another id
 * alone is not enough: when a letter was deleted on another device, an older
 * one is the newest again.
 */
function isNewLetter(
  letterBefore: NewestLetter | null,
  newestLetter: NewestLetter | null,
): newestLetter is NewestLetter {
  if (newestLetter === null) {
    return false;
  }
  return (
    letterBefore === null ||
    (newestLetter.id !== letterBefore.id &&
      Date.parse(newestLetter.created_at) >=
        Date.parse(letterBefore.created_at))
  );
}

/** Wait for some milliseconds. */
function wait(milliseconds: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, milliseconds);
  });
}

/** Ask the browser to warn before the tab is closed. */
function warnBeforeClosing(event: BeforeUnloadEvent): void {
  event.preventDefault();
}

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
  let runningChoices = 0;
  // Stops the running upload; undefined without one.
  let uploadStopper: AbortController | undefined;
  // Looks for the letter once more; set while the result is not known.
  let checkArrivalOnceMore: (() => Promise<void>) | undefined;
  // The files that are ready to send, so a second try draws nothing again.
  let preparedFiles = new WeakMap<File, Blob>();
  const listeners = new Set<() => void>();

  function changeState(changedFields: Partial<LetterUploadState>): void {
    state = { ...state, ...changedFields };
    // Here and not in the page, because the upload also runs while another
    // page is open. Adding the same function twice has no effect.
    if (runningPhases.includes(state.phase)) {
      window.addEventListener("beforeunload", warnBeforeClosing);
    } else {
      window.removeEventListener("beforeunload", warnBeforeClosing);
    }
    for (const listener of listeners) {
      listener();
    }
  }

  function releasePreview({ previewUrl }: LetterFileEntry): void {
    if (previewUrl !== null) {
      URL.revokeObjectURL(previewUrl);
    }
  }

  /** Go back to the list with a message; all files stay. */
  function showProblem(problem: LetterUploadProblem): void {
    changeState({
      phase: "editing",
      problem,
      problemCount: state.problemCount + 1,
    });
  }

  /** Show an error; a position names the wrong file of the list. */
  function showError(error: unknown, filePosition: number | null = null): void {
    const wrongEntry =
      filePosition === null ? undefined : state.entries.at(filePosition);
    showProblem({ kind: "error", error, entryId: wrongEntry?.id ?? null });
  }

  /** Delete the sent files and show the number of the letter. */
  function showArrival(
    transactionNumber: string,
    connection: LetterConnection,
  ): void {
    state.entries.forEach(releasePreview);
    preparedFiles = new WeakMap();
    changeState({
      ...emptyLetterUploadState,
      phase: "arrived",
      arrivedTransactionNumber: transactionNumber,
    });
    connection.onArrived();
  }

  /** Make all files ready, one after the other, so the memory stays small. */
  async function prepareFiles(): Promise<Blob[]> {
    const startedSessionNumber = sessionNumber;
    const readyFiles: Blob[] = [];
    for (const { file, fileType } of state.entries) {
      const readyFile =
        preparedFiles.get(file) ?? (await prepareLetterFile(file, fileType));
      if (startedSessionNumber !== sessionNumber) {
        break;
      }
      preparedFiles.set(file, readyFile);
      readyFiles.push(readyFile);
    }
    return readyFiles;
  }

  /**
   * Look for the letter after an unclear end. "Not arrived" needs a good
   * answer of the last look; an older answer could be too early.
   */
  async function checkArrival(
    letterBefore: NewestLetter | null,
    connection: LetterConnection,
    waitingTimes: readonly number[],
  ): Promise<void> {
    const startedSessionNumber = sessionNumber;
    changeState({ phase: "checkingArrival" });
    let isLastLookGood = false;
    for (const waitingTime of waitingTimes) {
      await wait(waitingTime);
      if (startedSessionNumber !== sessionNumber) {
        return;
      }
      let newestLetter: NewestLetter | null = null;
      try {
        newestLetter = await connection.readNewestLetter();
        isLastLookGood = true;
      } catch {
        isLastLookGood = false;
      }
      if (startedSessionNumber !== sessionNumber) {
        return;
      }
      if (isNewLetter(letterBefore, newestLetter)) {
        showArrival(newestLetter.transaction_number, connection);
        return;
      }
    }

    if (isLastLookGood) {
      showProblem({ kind: "notArrived" });
      return;
    }
    checkArrivalOnceMore = () => checkArrival(letterBefore, connection, [0]);
    changeState({ phase: "arrivalUnknown" });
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
      if (files.length === 0 || state.phase !== "editing") {
        return 0;
      }
      const startedSessionNumber = sessionNumber;
      runningChoices += 1;
      changeState({ isReadingFiles: true });
      const fileChecks = await Promise.all(files.map(checkLetterFile));
      if (startedSessionNumber !== sessionNumber) {
        return 0;
      }
      runningChoices -= 1;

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
        isReadingFiles: runningChoices > 0,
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
      if (
        state.phase !== "editing" ||
        oldIndex < 0 ||
        newIndex < 0 ||
        newIndex >= state.entries.length
      ) {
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
      if (state.phase !== "editing" || removedEntry === undefined) {
        return;
      }
      releasePreview(removedEntry);
      // A message about this file goes away with it.
      const isProblemGone =
        state.problem?.kind === "error" && state.problem.entryId === entryId;
      changeState({
        entries: state.entries.filter(({ id }) => id !== entryId),
        problem: isProblemGone ? null : state.problem,
      });
    },

    /**
     * Send the list as one letter. A second call while it runs does nothing,
     * so a double click sends once.
     *
     * @param connection - The requests to the server.
     */
    async sendLetter(connection: LetterConnection): Promise<void> {
      if (
        state.phase !== "editing" ||
        state.isReadingFiles ||
        state.entries.length === 0
      ) {
        return;
      }
      const startedSessionNumber = sessionNumber;
      const isSessionOver = () => startedSessionNumber !== sessionNumber;
      changeState({
        phase: "preparing",
        problem: null,
        refusedFiles: [],
        sentPercent: 0,
        isStoppedByUser: false,
      });

      const readyFiles = await prepareFiles();
      if (isSessionOver()) {
        return;
      }
      const tooLargeFilePosition = readyFiles.findIndex(
        ({ size }) => size > maximumLetterFileBytes,
      );
      if (tooLargeFilePosition >= 0) {
        showError(
          createBrowserCheckError("file_too_large"),
          tooLargeFilePosition,
        );
        return;
      }
      if (
        readyFiles.reduce((sum, { size }) => sum + size, 0) > maximumLetterBytes
      ) {
        showError(createBrowserCheckError("request_too_large"));
        return;
      }

      // Without the newest letter of now, an unclear end could never be
      // cleared up. So nothing is sent when this fails.
      let letterBefore: NewestLetter | null;
      try {
        letterBefore = await connection.readNewestLetter();
      } catch (error) {
        if (!isSessionOver()) {
          showError(error);
        }
        return;
      }
      if (isSessionOver()) {
        return;
      }

      uploadStopper = new AbortController();
      changeState({ phase: "sending" });
      try {
        const newLetter = await connection.uploadFiles(readyFiles, {
          signal: uploadStopper.signal,
          onProgress: (sentPart) => {
            if (!isSessionOver() && state.phase === "sending") {
              changeState({ sentPercent: Math.floor(sentPart * 100) });
            }
          },
          onBodySent: () => {
            if (!isSessionOver() && state.phase === "sending") {
              changeState({ phase: "waitingForAnswer" });
            }
          },
        });
        if (!isSessionOver()) {
          showArrival(newLetter.transaction_number, connection);
        }
      } catch (error) {
        if (isSessionOver()) {
          return;
        }
        if (isResultUnknown(error)) {
          await checkArrival(
            letterBefore,
            connection,
            arrivalCheckWaitMilliseconds,
          );
          return;
        }
        showError(error, error instanceof ApiError ? error.filePosition : null);
      }
    },

    /**
     * Stop the upload while the files are sent. The last bytes can already
     * be on the server, so the app looks for the letter also then.
     */
    stopSending(): void {
      if (state.phase === "sending") {
        changeState({ isStoppedByUser: true });
        uploadStopper?.abort();
      }
    },

    /** Look for the letter once more, after a look that failed. */
    async checkArrivalAgain(): Promise<void> {
      if (state.phase === "arrivalUnknown") {
        await checkArrivalOnceMore?.();
      }
    },

    /** Begin with an empty list after a letter has arrived. */
    startNextLetter(): void {
      if (state.phase === "arrived") {
        changeState(emptyLetterUploadState);
      }
    },

    /**
     * Delete all files, their pictures and every message about them, and
     * stop a running upload.
     */
    clear(): void {
      sessionNumber += 1;
      runningChoices = 0;
      uploadStopper?.abort();
      uploadStopper = undefined;
      checkArrivalOnceMore = undefined;
      preparedFiles = new WeakMap();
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
