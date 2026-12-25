"use client";

/**
 * The list of the chosen files on the upload page (SCREENS S-10; PRD U-04 to
 * U-07) with everything that belongs to more than one file: dragging, the
 * dialog to cut, and the two file fields to replace a file. A basic part
 * (SCREENS §2.4).
 */
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { flushSync } from "react-dom";

import { LetterCutDialog } from "@/features/letters/components/LetterCutDialog";
import { LetterFileItem } from "@/features/letters/components/LetterFileItem";
import { useLetterFileDrag } from "@/features/letters/hooks/useLetterFileDrag";
import {
  getLetterFileControlId,
  type LetterFileListActions,
} from "@/features/letters/hooks/useLetterFileList";
import { acceptedLetterFileTypes } from "@/features/letters/letter-file-type";
import { canDrawLetterPictures } from "@/features/letters/letter-picture-drawing";
import type { PictureCut } from "@/features/letters/letter-picture-edit";
import type { LetterFileEntry } from "@/features/letters/letter-upload-store";

/** Props of {@link LetterFileList}. */
export type LetterFileListProps = {
  /** The files in their order. */
  entries: readonly LetterFileEntry[];
  /** True while the letter is on its way; then nothing can change. */
  isLocked: boolean;
  /** True when no new file can come into the list. */
  isReplacingOff: boolean;
  /** The file that the server or the browser refused, with the reason. */
  wrongFile: { entryId: string; errorText: string } | null;
  /** The place that a refused new file did not get, with the reason. */
  refusedReplacement: { entryId: string; text: string; count: number } | null;
  /** The changes of the list. */
  actions: LetterFileListActions;
};

/**
 * The files as a numbered list.
 *
 * @param props - See {@link LetterFileListProps}.
 * @returns The list with its hidden file fields and the open dialog.
 */
export function LetterFileList({
  entries,
  isLocked,
  isReplacingOff,
  wrongFile,
  refusedReplacement,
  actions,
}: LetterFileListProps) {
  // The list is empty on the server, so this always runs in the browser.
  const [canDrawPictures] = useState(canDrawLetterPictures);
  const [cutEntryId, setCutEntryId] = useState<string | null>(null);
  const photoInputRef = useRef<HTMLInputElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  // The file that the next chosen one replaces.
  const replacedEntryIdRef = useRef<string | null>(null);
  const { listRef, drag, startDrag } = useLetterFileDrag(
    isLocked,
    actions.dropFile,
  );

  // Next.js keeps a page that the user left with its state; the dialog must
  // not be open when the user comes back.
  useEffect(
    () => () => {
      setCutEntryId(null);
    },
    [],
  );

  // Without its entry the dialog is gone too, for example after a logout.
  const cutIndex = isLocked
    ? -1
    : entries.findIndex(({ id }) => id === cutEntryId);
  const cutEntry = cutIndex < 0 ? undefined : entries[cutIndex];

  /** Close the dialog and go back to the button that opened it. */
  function closeCutDialog(entryId: string, newCut: PictureCut | null): void {
    // The page can take the focus only when the dialog is gone.
    flushSync(() => {
      setCutEntryId(null);
    });
    document.getElementById(getLetterFileControlId(entryId, "cut"))?.focus();
    if (newCut !== null) {
      actions.cutFile(entryId, newCut);
    }
  }

  function openFileField(
    entryId: string,
    fileField: HTMLInputElement | null,
  ): void {
    replacedEntryIdRef.current = entryId;
    fileField?.click();
  }

  function takeNewFile(event: ChangeEvent<HTMLInputElement>): void {
    // The file is read first: an empty field also empties its file list.
    // Only an empty field reports the same file a second time.
    const newFile = event.target.files?.[0];
    event.target.value = "";
    if (newFile !== undefined && replacedEntryIdRef.current !== null) {
      void actions.replaceFile(replacedEntryIdRef.current, newFile);
    }
  }

  return (
    <>
      {/* Safari drops the list role of a list without bullets. */}
      <ol ref={listRef} role="list" className="flex flex-col gap-6">
        {entries.map((entry, index) => {
          const { id } = entry;
          const oldIndex =
            drag === null
              ? -1
              : entries.findIndex((other) => other.id === drag.entryId);
          const isDropPlace =
            drag !== null && drag.newIndex === index && index !== oldIndex;
          return (
            <LetterFileItem
              key={id}
              entry={entry}
              number={index + 1}
              total={entries.length}
              isLocked={isLocked}
              isReplacingOff={isReplacingOff}
              canDrawPictures={canDrawPictures}
              errorText={
                wrongFile?.entryId === id ? wrongFile.errorText : null
              }
              replacementError={
                refusedReplacement?.entryId === id ? refusedReplacement : null
              }
              dragOffset={drag?.entryId === id ? drag.offset : null}
              dropLine={
                isDropPlace ? (index < oldIndex ? "above" : "below") : null
              }
              onHandleDown={(event) => startDrag(event, id, index)}
              actions={{
                onMove: (direction) => actions.moveFile(id, direction),
                onRemove: () => actions.removeFile(id),
                onRotate: () => actions.rotateFile(id),
                onCut: () => setCutEntryId(id),
                onTakeAgain: () => openFileField(id, photoInputRef.current),
                onChooseAnother: () => openFileField(id, fileInputRef.current),
              }}
            />
          );
        })}
      </ol>

      <input
        ref={photoInputRef}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        data-slot="letter-replace-photo-input"
        onChange={takeNewFile}
      />
      <input
        ref={fileInputRef}
        type="file"
        accept={acceptedLetterFileTypes}
        hidden
        data-slot="letter-replace-file-input"
        onChange={takeNewFile}
      />

      {cutEntry !== undefined && cutEntry.pictureUrl !== null && (
        <LetterCutDialog
          number={cutIndex + 1}
          pictureUrl={cutEntry.pictureUrl}
          edit={cutEntry.edit}
          onApply={(cut) => closeCutDialog(cutEntry.id, cut)}
          onCancel={() => closeCutDialog(cutEntry.id, null)}
        />
      )}
    </>
  );
}
