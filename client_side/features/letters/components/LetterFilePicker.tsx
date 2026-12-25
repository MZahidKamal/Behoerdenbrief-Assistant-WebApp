"use client";

/**
 * The part of the upload page that takes files (SCREENS S-10; PRD U-01 to
 * U-03): "Take a photo" on touch screens, "Choose files" everywhere and a
 * drop zone for the mouse. A basic part (SCREENS §2.4).
 */
import { Camera, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, type ChangeEvent } from "react";

import { Button } from "@/components/ui/button";
import { useFileDrop } from "@/features/letters/hooks/useFileDrop";

// Only a help for the file window of the browser. The first bytes of each
// file decide (letter-file-type.ts).
const acceptedFileTypes =
  "image/jpeg,image/png,image/heic,image/heif,application/pdf," +
  ".jpg,.jpeg,.png,.heic,.heif,.pdf";

/** Props of {@link LetterFilePicker}. */
export type LetterFilePickerProps = {
  /** True when no file can be added now. */
  isDisabled: boolean;
  /** Called with the chosen, photographed or dropped files. */
  onFilesChosen: (files: File[]) => void;
};

/**
 * The buttons and the drop zone. The two file fields are hidden, because
 * their words come from the browser; the buttons open them.
 *
 * @param props - See {@link LetterFilePickerProps}.
 * @returns The drop zone with the buttons.
 */
export function LetterFilePicker({
  isDisabled,
  onFilesChosen,
}: LetterFilePickerProps) {
  const translateUpload = useTranslations("letterUpload");
  const photoInputRef = useRef<HTMLInputElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const dropZoneHandlers = useFileDrop(isDisabled, onFilesChosen);

  function takeChosenFiles(event: ChangeEvent<HTMLInputElement>) {
    // The copy comes first: an empty field also empties its file list. Only
    // an empty field reports the same file again after it was removed.
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    onFilesChosen(files);
  }

  return (
    <div
      data-slot="letter-drop-zone"
      className="flex flex-col gap-4 rounded-input pointer-fine:border pointer-fine:border-dashed pointer-fine:border-border-strong pointer-fine:p-5"
      {...dropZoneHandlers}
    >
      <p className="hidden text-body text-foreground pointer-fine:block">
        {translateUpload("dropText")}
      </p>
      <div className="flex flex-wrap gap-3">
        <Button
          type="button"
          variant="secondary"
          className="hidden pointer-coarse:inline-flex"
          disabled={isDisabled}
          onClick={() => photoInputRef.current?.click()}
        >
          <Camera aria-hidden="true" data-icon="inline-start" />
          {translateUpload("takePhotoButton")}
        </Button>
        <Button
          type="button"
          variant="secondary"
          disabled={isDisabled}
          onClick={() => fileInputRef.current?.click()}
        >
          <Upload aria-hidden="true" data-icon="inline-start" />
          {translateUpload("chooseFilesButton")}
        </Button>
      </div>
      <input
        ref={photoInputRef}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        data-slot="letter-photo-input"
        onChange={takeChosenFiles}
      />
      <input
        ref={fileInputRef}
        type="file"
        accept={acceptedFileTypes}
        multiple
        hidden
        data-slot="letter-file-input"
        onChange={takeChosenFiles}
      />
      <p className="text-small text-muted-foreground">
        {translateUpload("limitsText")}
      </p>
    </div>
  );
}
