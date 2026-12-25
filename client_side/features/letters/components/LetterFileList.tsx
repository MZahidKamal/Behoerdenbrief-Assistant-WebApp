"use client";

/**
 * The list of the chosen files on the upload page (SCREENS S-10; PRD U-04,
 * U-05): a picture, the number, the name and three buttons for each file. A
 * basic part (SCREENS §2.4); rotate, crop and retake come with T-238.
 */
import {
  ArrowDown,
  ArrowUp,
  CircleAlert,
  FileText,
  ImageIcon,
  Trash2,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  getLetterFileControlId,
  type LetterFileControl,
} from "@/features/letters/hooks/useLetterFileList";
import type { LetterFileEntry } from "@/features/letters/letter-upload-store";

/** The picture of a file, or an icon when there is nothing to show. */
function LetterFilePreview({
  previewUrl,
  number,
}: {
  previewUrl: string | null;
  number: number;
}) {
  const translateUpload = useTranslations("letterUpload");
  // Most browsers cannot show a HEIC photo; then the icon takes its place.
  const [isPictureBroken, setIsPictureBroken] = useState(false);
  const FileIcon = previewUrl === null ? FileText : ImageIcon;

  return (
    <div className="grid h-20 w-16 shrink-0 place-items-center overflow-hidden rounded-chip bg-muted text-muted-foreground">
      {previewUrl === null || isPictureBroken ? (
        <FileIcon aria-hidden="true" className="size-6" />
      ) : (
        // The picture is only in the memory of the browser, so the image
        // service of Next.js cannot load it.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={previewUrl}
          alt={translateUpload("previewAlternativeText", { number })}
          decoding="async"
          className="size-full object-cover"
          onError={() => {
            setIsPictureBroken(true);
          }}
        />
      )}
    </div>
  );
}

/** Props of {@link LetterFileList}. */
export type LetterFileListProps = {
  /** The files in their order. */
  entries: readonly LetterFileEntry[];
  /** True while the letter is on its way; then nothing can change. */
  isLocked: boolean;
  /** The file that the server or the browser refused, with the reason. */
  wrongFile: { entryId: string; errorText: string } | null;
  /** Called to move a file one place. */
  onMove: (entryId: string, direction: "up" | "down") => void;
  /** Called to remove a file. */
  onRemove: (entryId: string) => void;
};

/**
 * The files as a numbered list. The names of the buttons hold only the
 * number, because an error report can keep the name of a clicked button.
 *
 * @param props - See {@link LetterFileListProps}.
 * @returns The list element.
 */
export function LetterFileList({
  entries,
  isLocked,
  wrongFile,
  onMove,
  onRemove,
}: LetterFileListProps) {
  const translateUpload = useTranslations("letterUpload");

  return (
    // Safari drops the list role of a list without bullets.
    <ol role="list" className="flex flex-col gap-5">
      {entries.map(({ id, file, previewUrl }, index) => {
        const number = index + 1;
        const controls = [
          {
            control: "up",
            label: translateUpload("moveUpButton", { number }),
            icon: ArrowUp,
            isDisabled: index === 0,
            onClick: () => onMove(id, "up"),
          },
          {
            control: "down",
            label: translateUpload("moveDownButton", { number }),
            icon: ArrowDown,
            isDisabled: index === entries.length - 1,
            onClick: () => onMove(id, "down"),
          },
          {
            control: "remove",
            label: translateUpload("removeButton", { number }),
            icon: Trash2,
            isDisabled: false,
            onClick: () => onRemove(id),
          },
        ] satisfies { control: LetterFileControl; [other: string]: unknown }[];

        return (
          <li key={id} className="flex min-w-0 gap-3">
            <LetterFilePreview previewUrl={previewUrl} number={number} />
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <p className="text-body font-medium text-foreground">
                {translateUpload("fileNumberText", { number })}
              </p>
              <p className="text-small wrap-anywhere text-muted-foreground">
                <bdi>{file.name}</bdi>
              </p>
              {previewUrl === null && (
                <p className="text-small text-muted-foreground">
                  {translateUpload("pdfHint")}
                </p>
              )}
              {wrongFile?.entryId === id && (
                <p
                  data-slot="letter-file-error"
                  className="flex gap-1.5 text-small text-destructive"
                >
                  <CircleAlert
                    aria-hidden="true"
                    className="mt-1 size-[13px] shrink-0"
                  />
                  {wrongFile.errorText}
                </p>
              )}
              <div className="flex flex-wrap gap-2 pt-1">
                {controls.map(
                  ({ control, label, icon: ControlIcon, isDisabled, onClick }) => (
                    <Button
                      key={control}
                      id={getLetterFileControlId(id, control)}
                      type="button"
                      variant="outline"
                      size="icon"
                      aria-label={label}
                      disabled={isLocked || isDisabled}
                      onClick={onClick}
                    >
                      <ControlIcon aria-hidden="true" />
                    </Button>
                  ),
                )}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
