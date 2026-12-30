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
import {
  drawSmallLetterPicture,
  isDrawnLetterFileType,
  prepareLetterFile,
} from "@/features/letters/letter-picture-drawing";
import {
  emptyPictureEdit,
  isPictureEdited,
  pictureSides,
  turnPictureRight,
  type PictureCut,
  type PictureEdit,
} from "@/features/letters/letter-picture-edit";
import { ApiError, UploadResultUnknownError } from "@/lib/api";
import { trackUpload } from "@/lib/running-changes";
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
  /** The file as the user chose it; an edit never changes it. */
  file: File;
  /** The type that the first bytes show. */
  fileType: LetterFileType;
  /** The rotation and the cut of the user. */
  edit: PictureEdit;
  /** The address of the whole picture in the memory; null for a PDF. */
  pictureUrl: string | null;
  /**
   * The address of the picture for the list, with the rotation and the cut.
   * Null for a PDF, and when an edited picture could not be drawn.
   */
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

/** Why a file did not take the place of another; the old one is still there. */
export type RefusedLetterReplacement = {
  /** The entry that kept its old file. */
  entryId: string;
  reason: LetterFileRefusalReason;
};

/** The code of the error for an edited photo that could not be drawn. */
export const pictureDrawingFailedCode = "picture_drawing_failed";

/**
 * Where the letter is on its way. The list changes only while `editing`.
 *
 * - `preparing`: the photos are drawn again.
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
  /** The refused file of the last replacement, or null. */
  refusedReplacement: RefusedLetterReplacement | null;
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
  refusedReplacement: null,
  choiceCount: 0,
  isReadingFiles: false,
  phase: "editing",
  sentPercent: 0,
  isStoppedByUser: false,
  problem: null,
  problemCount: 0,
  arrivedTransactionNumber: null,
};

/** The part of a letter that the store shows. */
export type UploadedLetter = { transaction_number: string };

/** What the store needs from the server (letter-connection.ts). */
export type LetterConnection = {
  /** Find the letter that came with this key, or null when there is none. */
  findUploadedLetter: (uploadKey: string) => Promise<UploadedLetter | null>;
  /**
   * Send the files as one letter. The server makes only one letter for one
   * key, also when the same request reaches it twice.
   */
  uploadFiles: (
    files: readonly Blob[],
    uploadKey: string,
    events: {
      signal: AbortSignal;
      onProgress: (sentPart: number) => void;
      onBodySent: () => void;
    },
  ) => Promise<UploadedLetter>;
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

/** Build the fields of an entry for a checked file, without any edit. */
function createEntryContent(
  file: File,
  fileType: LetterFileType,
): Omit<LetterFileEntry, "id"> {
  const pictureUrl =
    fileType === "application/pdf" ? null : URL.createObjectURL(file);
  return {
    file,
    fileType,
    edit: emptyPictureEdit,
    pictureUrl,
    previewUrl: pictureUrl,
  };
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
  // Tells lib/running-changes.ts how the running upload ended.
  let endTrackedUpload: ((hasArrived: boolean) => void) | undefined;
  // Looks for the letter once more; set while the result is not known.
  let checkArrivalOnceMore: (() => Promise<void>) | undefined;
  // The files that are ready to send, so a second try draws nothing again.
  // Each one belongs to one edit; after another edit it is not used.
  let preparedFiles = new WeakMap<File, { edit: PictureEdit; blob: Blob }>();
  // The key of the last upload and the list that it stands for. The list is
  // only a text with numbers, so a removed file does not stay in the memory.
  let lastUpload: { key: string; listDescription: string } | undefined;
  let nextFileNumber = 1;
  const fileNumbers = new WeakMap<File, number>();
  // The entries whose small picture is drawn right now.
  const previewDrawings = new Set<string>();
  const listeners = new Set<() => void>();

  function changeState(changedFields: Partial<LetterUploadState>): void {
    state = { ...state, ...changedFields };
    // Here and not in the page, because the upload also runs while another
    // page is open. Adding the same function twice has no effect.
    if (runningPhases.includes(state.phase)) {
      window.addEventListener("beforeunload", warnBeforeClosing);
      if (endTrackedUpload === undefined) {
        const uploadEnd = Promise.withResolvers<boolean>();
        endTrackedUpload = uploadEnd.resolve;
        void trackUpload(uploadEnd.promise);
      }
    } else {
      window.removeEventListener("beforeunload", warnBeforeClosing);
      endTrackedUpload?.(state.phase === "arrived");
      endTrackedUpload = undefined;
    }
    for (const listener of listeners) {
      listener();
    }
  }

  /** Take the small picture out of the memory, but not the whole one. */
  function releasePreview({ pictureUrl, previewUrl }: LetterFileEntry): void {
    if (previewUrl !== null && previewUrl !== pictureUrl) {
      URL.revokeObjectURL(previewUrl);
    }
  }

  /** Take both pictures of an entry out of the memory. */
  function releasePictures(entry: LetterFileEntry): void {
    releasePreview(entry);
    if (entry.pictureUrl !== null) {
      URL.revokeObjectURL(entry.pictureUrl);
    }
  }

  function findEntry(entryId: string): LetterFileEntry | undefined {
    return state.entries.find(({ id }) => id === entryId);
  }

  /** Give the entries with some fields of one entry changed. */
  function changeEntry(
    entryId: string,
    changedFields: Partial<LetterFileEntry>,
  ): LetterFileEntry[] {
    return state.entries.map((entry) =>
      entry.id === entryId ? { ...entry, ...changedFields } : entry,
    );
  }

  /** Give the messages without the ones about this entry. */
  function getMessagesWithout(
    entryId: string,
  ): Pick<LetterUploadState, "problem" | "refusedReplacement"> {
    const { problem, refusedReplacement } = state;
    const isProblemGone =
      problem?.kind === "error" && problem.entryId === entryId;
    return {
      problem: isProblemGone ? null : problem,
      refusedReplacement:
        refusedReplacement?.entryId === entryId ? null : refusedReplacement,
    };
  }

  /**
   * Draw the small picture of an edited photo. Only one drawing runs for
   * each entry; when the photo changes meanwhile, it is drawn once more.
   */
  async function drawPreview(entryId: string): Promise<void> {
    if (previewDrawings.has(entryId)) {
      return;
    }
    previewDrawings.add(entryId);
    // The id of a removed entry never comes back, so a drawing that ends
    // after a logout finds no entry and shows nothing.
    let entry = findEntry(entryId);
    while (entry !== undefined && isPictureEdited(entry.edit)) {
      const { file, edit } = entry;
      const smallPicture = await drawSmallLetterPicture(file, edit);
      entry = findEntry(entryId);
      if (entry?.file === file && entry.edit === edit) {
        const previewUrl =
          smallPicture === null ? null : URL.createObjectURL(smallPicture);
        changeState({ entries: changeEntry(entryId, { previewUrl }) });
        releasePreview(entry);
        break;
      }
    }
    previewDrawings.delete(entryId);
  }

  /** Give a photo a new edit; its small picture follows a moment later. */
  function changePicture(
    entryId: string,
    getNewEdit: (edit: PictureEdit) => PictureEdit,
  ): void {
    const entry = findEntry(entryId);
    if (
      state.phase !== "editing" ||
      entry === undefined ||
      !isDrawnLetterFileType(entry.fileType)
    ) {
      return;
    }
    // The edit counts at once, also when "Send" comes before the picture.
    const edit = getNewEdit(entry.edit);
    const isEdited = isPictureEdited(edit);
    changeState({
      ...getMessagesWithout(entryId),
      entries: changeEntry(entryId, {
        edit,
        previewUrl: isEdited ? entry.previewUrl : entry.pictureUrl,
      }),
    });
    if (isEdited) {
      void drawPreview(entryId);
    } else {
      releasePreview(entry);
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
    state.entries.forEach(releasePictures);
    preparedFiles = new WeakMap();
    // The same files once more are a new letter.
    lastUpload = undefined;
    changeState({
      ...emptyLetterUploadState,
      phase: "arrived",
      arrivedTransactionNumber: transactionNumber,
    });
    connection.onArrived();
  }

  /**
   * Make all files ready, one after the other, so the memory stays small.
   * Gives null when nothing may be sent: an edited photo could not be drawn,
   * or the session has ended.
   */
  async function prepareFiles(): Promise<Blob[] | null> {
    const startedSessionNumber = sessionNumber;
    const readyFiles: Blob[] = [];
    for (const [position, entry] of state.entries.entries()) {
      const { file, fileType, edit } = entry;
      const preparedFile = preparedFiles.get(file);
      let readyFile = preparedFile?.edit === edit ? preparedFile.blob : null;
      try {
        readyFile ??= await prepareLetterFile(file, fileType, edit);
      } catch {
        // Never the original in its place: it shows what the user cut away.
        readyFile = null;
      }
      if (startedSessionNumber !== sessionNumber) {
        return null;
      }
      if (readyFile === null) {
        showError(createBrowserCheckError(pictureDrawingFailedCode), position);
        return null;
      }
      preparedFiles.set(file, { edit, blob: readyFile });
      readyFiles.push(readyFile);
    }
    return readyFiles;
  }

  /** Describe the files, their order, their rotations and their cuts. */
  function describeList(): string {
    return JSON.stringify(
      state.entries.map(({ file, edit }) => {
        let fileNumber = fileNumbers.get(file);
        if (fileNumber === undefined) {
          fileNumber = nextFileNumber;
          nextFileNumber += 1;
          fileNumbers.set(file, fileNumber);
        }
        const cutPercents = pictureSides.map((side) => edit.cut[side]);
        return [fileNumber, edit.rotation, ...cutPercents];
      }),
    );
  }

  /**
   * Give the key for the list of now. The same list keeps its key after
   * every end but an arrived letter, so a letter that arrives late and a
   * second try are the same letter. Another list gets another key.
   */
  function getUploadKey(): string {
    const listDescription = describeList();
    if (lastUpload?.listDescription !== listDescription) {
      lastUpload = { key: crypto.randomUUID(), listDescription };
    }
    return lastUpload.key;
  }

  /**
   * Look for the letter after an unclear end. "Not arrived" needs a good
   * answer of the last look; an older answer could be too early.
   */
  async function checkArrival(
    uploadKey: string,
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
      let uploadedLetter: UploadedLetter | null = null;
      try {
        uploadedLetter = await connection.findUploadedLetter(uploadKey);
        isLastLookGood = true;
      } catch {
        isLastLookGood = false;
      }
      if (startedSessionNumber !== sessionNumber) {
        return;
      }
      if (uploadedLetter !== null) {
        showArrival(uploadedLetter.transaction_number, connection);
        return;
      }
    }

    if (isLastLookGood) {
      showProblem({ kind: "notArrived" });
      return;
    }
    checkArrivalOnceMore = () => checkArrival(uploadKey, connection, [0]);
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
            ...createEntryContent(file, fileType),
          });
          nextEntryNumber += 1;
        }
      });
      changeState({
        entries: [...state.entries, ...newEntries],
        refusedFiles,
        refusedReplacement: null,
        choiceCount: state.choiceCount + 1,
        isReadingFiles: runningChoices > 0,
      });
      return newEntries.length;
    },

    /**
     * Move a file to another place. A place outside the list changes
     * nothing.
     *
     * @param entryId - The id of the entry.
     * @param newIndex - The new place; the first page is 0.
     */
    moveEntry(entryId: string, newIndex: number): void {
      const movedEntry = findEntry(entryId);
      if (
        state.phase !== "editing" ||
        movedEntry === undefined ||
        newIndex < 0 ||
        newIndex >= state.entries.length
      ) {
        return;
      }
      const entries = state.entries.filter((entry) => entry !== movedEntry);
      entries.splice(newIndex, 0, movedEntry);
      changeState({ entries });
    },

    /**
     * Turn a photo by 90 degrees to the right; its cut turns with it.
     *
     * @param entryId - The id of the entry.
     */
    rotateEntry(entryId: string): void {
      changePicture(entryId, turnPictureRight);
    },

    /**
     * Cut a photo. The new cut takes the place of the old one.
     *
     * @param entryId - The id of the entry.
     * @param cut - The part to cut away from each side.
     */
    cutEntry(entryId: string, cut: PictureCut): void {
      changePicture(entryId, ({ rotation }) => ({ rotation, cut }));
    },

    /**
     * Put another file in the place of an entry, without rotation and cut.
     * A refused file changes nothing but the message.
     *
     * @param entryId - The id of the entry.
     * @param file - The new file.
     * @returns True when the entry has the new file.
     */
    async replaceEntry(entryId: string, file: File): Promise<boolean> {
      if (state.phase !== "editing" || findEntry(entryId) === undefined) {
        return false;
      }
      const startedSessionNumber = sessionNumber;
      runningChoices += 1;
      changeState({ isReadingFiles: true });
      const { fileType, reason } = await checkLetterFile(file);
      if (startedSessionNumber !== sessionNumber) {
        return false;
      }
      runningChoices -= 1;
      const isReadingFiles = runningChoices > 0;

      // The entry could be gone, because the list works while a file is read.
      const oldEntry = findEntry(entryId);
      if (oldEntry === undefined) {
        changeState({ isReadingFiles });
        return false;
      }
      if (fileType === null) {
        changeState({
          isReadingFiles,
          refusedFiles: [],
          refusedReplacement: { entryId, reason },
          choiceCount: state.choiceCount + 1,
        });
        return false;
      }
      changeState({
        ...getMessagesWithout(entryId),
        isReadingFiles,
        entries: changeEntry(entryId, createEntryContent(file, fileType)),
      });
      releasePictures(oldEntry);
      return true;
    },

    /**
     * Take a file out of the list and out of the memory.
     *
     * @param entryId - The id of the entry.
     */
    removeEntry(entryId: string): void {
      const removedEntry = findEntry(entryId);
      if (state.phase !== "editing" || removedEntry === undefined) {
        return;
      }
      releasePictures(removedEntry);
      // A message about this file goes away with it.
      changeState({
        ...getMessagesWithout(entryId),
        entries: state.entries.filter(({ id }) => id !== entryId),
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
        refusedReplacement: null,
        sentPercent: 0,
        isStoppedByUser: false,
      });

      const readyFiles = await prepareFiles();
      if (readyFiles === null || isSessionOver()) {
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

      const uploadKey = getUploadKey();
      uploadStopper = new AbortController();
      changeState({ phase: "sending" });
      try {
        const newLetter = await connection.uploadFiles(readyFiles, uploadKey, {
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
            uploadKey,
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
      lastUpload = undefined;
      preparedFiles = new WeakMap();
      state.entries.forEach(releasePictures);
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
