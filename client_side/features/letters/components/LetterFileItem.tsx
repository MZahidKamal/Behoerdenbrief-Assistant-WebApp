"use client";

/**
 * One file in the list of the upload page (SCREENS S-10; PRD U-04 to U-07):
 * a handle to drag it, the small picture, the number, the name, messages
 * about it and its buttons. A basic part (SCREENS §2.4).
 */
import {
  ArrowDown,
  ArrowUp,
  Camera,
  CircleAlert,
  Crop,
  FileText,
  GripVertical,
  ImageIcon,
  RotateCw,
  Trash2,
  Upload,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useState, type PointerEvent } from "react";

import { Button } from "@/components/ui/button";
import {
  getLetterFileControlId,
  type LetterFileControl,
} from "@/features/letters/hooks/useLetterFileList";
import { isDrawnLetterFileType } from "@/features/letters/letter-picture-drawing";
import type { LetterFileEntry } from "@/features/letters/letter-upload-store";

/** The picture of a file, or an icon when there is nothing to show. */
function LetterFilePreview({
  entry: { fileType, previewUrl },
  number,
}: {
  entry: LetterFileEntry;
  number: number;
}) {
  const translateUpload = useTranslations("letterUpload");
  // Most browsers cannot show a HEIC photo; then the icon takes its place.
  const [isPictureBroken, setIsPictureBroken] = useState(false);
  const FileIcon = fileType === "application/pdf" ? FileText : ImageIcon;

  return (
    <div className="grid h-20 w-16 shrink-0 place-items-center overflow-hidden rounded-chip bg-muted text-muted-foreground">
      {previewUrl === null || isPictureBroken ? (
        <FileIcon aria-hidden="true" className="size-6" />
      ) : (
        // The picture is only in the memory of the browser, so the image
        // service of Next.js cannot load it. It is never cropped here, so
        // the user sees exactly what is sent. Without `draggable`, a drag
        // of the picture would look like a dropped file.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={previewUrl}
          alt={translateUpload("previewAlternativeText", { number })}
          decoding="async"
          draggable={false}
          className="size-full object-contain"
          onError={() => {
            setIsPictureBroken(true);
          }}
        />
      )}
    </div>
  );
}

/** A message about one file. */
function LetterFileMessage({
  slot,
  role,
  text,
}: {
  slot: string;
  role?: "alert";
  text: string;
}) {
  return (
    <p
      role={role}
      data-slot={slot}
      className="flex gap-1.5 text-small text-destructive"
    >
      <CircleAlert aria-hidden="true" className="mt-1 size-[13px] shrink-0" />
      {text}
    </p>
  );
}

/** What the buttons of one file do. */
export type LetterFileItemActions = {
  onMove: (direction: "up" | "down") => void;
  onRemove: () => void;
  onRotate: () => void;
  onCut: () => void;
  /** Opens the camera. */
  onTakeAgain: () => void;
  /** Opens the file window. */
  onChooseAnother: () => void;
};

/** Props of {@link LetterFileItem}. */
export type LetterFileItemProps = {
  entry: LetterFileEntry;
  /** The place in the list; the first is 1. */
  number: number;
  /** The number of files in the list. */
  total: number;
  /** True while nothing in the list can change. */
  isLocked: boolean;
  /** True when no new file can come into the list. */
  isReplacingOff: boolean;
  /** False when this browser cannot draw photos. */
  canDrawPictures: boolean;
  /** Why the letter was not sent because of this file, or null. */
  errorText: string | null;
  /** Why the last new file did not take this place, or null. */
  replacementError: { text: string; count: number } | null;
  /** How far the file is dragged in pixels; null when it is not dragged. */
  dragOffset: number | null;
  /** Shows a line where the dragged file will be. */
  dropLine: "above" | "below" | null;
  /** Called when the user takes the handle. */
  onHandleDown: (event: PointerEvent<HTMLElement>) => void;
  actions: LetterFileItemActions;
};

/**
 * One file of the list. The names of the buttons hold only the number,
 * because an error report can keep the name of a clicked button.
 *
 * @param props - See {@link LetterFileItemProps}.
 * @returns The list item.
 */
export function LetterFileItem({
  entry,
  number,
  total,
  isLocked,
  isReplacingOff,
  canDrawPictures,
  errorText,
  replacementError,
  dragOffset,
  dropLine,
  onHandleDown,
  actions,
}: LetterFileItemProps) {
  const translateUpload = useTranslations("letterUpload");
  const hintId = useId();
  const { id, file, fileType, previewUrl } = entry;
  const isPhoto = isDrawnLetterFileType(fileType);
  const isHandleOff = isLocked || total < 2;

  const iconButtons: {
    control: LetterFileControl;
    label: string;
    icon: LucideIcon;
    isDisabled: boolean;
    onClick: () => void;
  }[] = [
    {
      control: "up",
      label: translateUpload("moveUpButton", { number }),
      icon: ArrowUp,
      isDisabled: number === 1,
      onClick: () => actions.onMove("up"),
    },
    {
      control: "down",
      label: translateUpload("moveDownButton", { number }),
      icon: ArrowDown,
      isDisabled: number === total,
      onClick: () => actions.onMove("down"),
    },
    {
      control: "remove",
      label: translateUpload("removeButton", { number }),
      icon: Trash2,
      isDisabled: false,
      onClick: actions.onRemove,
    },
  ];

  const textButtons: {
    control: LetterFileControl;
    text: string;
    label: string;
    icon: LucideIcon;
    isShown: boolean;
    isDisabled: boolean;
    isOnlyForTouch?: boolean;
    onClick: () => void;
  }[] = [
    {
      control: "rotate",
      text: translateUpload("rotateButton"),
      label: translateUpload("rotateButtonLabel", { number }),
      icon: RotateCw,
      isShown: isPhoto,
      isDisabled: !canDrawPictures,
      onClick: actions.onRotate,
    },
    {
      control: "cut",
      text: translateUpload("cutButton"),
      label: translateUpload("cutButtonLabel", { number }),
      icon: Crop,
      isShown: isPhoto,
      isDisabled: !canDrawPictures,
      onClick: actions.onCut,
    },
    {
      control: "takeAgain",
      text: translateUpload("takeAgainButton"),
      label: translateUpload("takeAgainButtonLabel", { number }),
      icon: Camera,
      isShown: fileType !== "application/pdf",
      isDisabled: isReplacingOff,
      isOnlyForTouch: true,
      onClick: actions.onTakeAgain,
    },
    {
      control: "chooseAnother",
      text: translateUpload("chooseAnotherButton"),
      label: translateUpload("chooseAnotherButtonLabel", { number }),
      icon: Upload,
      isShown: true,
      isDisabled: isReplacingOff,
      onClick: actions.onChooseAnother,
    },
  ];

  return (
    <li
      data-slot="letter-file"
      data-dragged={dragOffset === null ? undefined : true}
      className="relative flex min-w-0 flex-col gap-2 data-dragged:z-10 data-dragged:rounded-input data-dragged:bg-popover data-dragged:shadow-menu"
      style={
        dragOffset === null
          ? undefined
          : { transform: `translateY(${dragOffset}px)` }
      }
    >
      {dropLine !== null && (
        <div
          aria-hidden="true"
          data-slot="letter-drop-line"
          className={`absolute inset-x-0 h-0.5 bg-primary ${
            dropLine === "above" ? "-top-3" : "-bottom-3"
          }`}
        />
      )}
      <div className="flex min-w-0 gap-3">
        {/* Only for mouse and finger; "up" and "down" do the same. Only
            here a finger does not scroll the page. */}
        <span
          aria-hidden="true"
          data-slot="letter-file-handle"
          data-disabled={isHandleOff ? true : undefined}
          className="-mx-2 grid w-11 shrink-0 cursor-grab touch-none place-items-center self-stretch text-muted-foreground select-none data-disabled:cursor-default data-disabled:touch-auto data-disabled:text-disabled-foreground"
          onPointerDown={isHandleOff ? undefined : onHandleDown}
          // The focus stays where it is.
          onMouseDown={(event) => event.preventDefault()}
        >
          <GripVertical className="size-5" />
        </span>
        <LetterFilePreview
          key={previewUrl}
          entry={entry}
          number={number}
        />
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <p className="text-body font-medium text-foreground">
            {translateUpload("fileNumberText", { number })}
          </p>
          <p className="text-small wrap-anywhere text-muted-foreground">
            <bdi>{file.name}</bdi>
          </p>
          {fileType === "application/pdf" && (
            <p className="text-small text-muted-foreground">
              {translateUpload("pdfHint")}
            </p>
          )}
        </div>
      </div>

      {(!isPhoto || !canDrawPictures) && (
        <p id={hintId} className="text-small text-muted-foreground">
          {translateUpload(isPhoto ? "drawingOffHint" : "noEditHint")}
        </p>
      )}
      {errorText !== null && (
        <LetterFileMessage slot="letter-file-error" text={errorText} />
      )}
      {replacementError !== null && (
        // A new element each time, so the same message is read out again.
        <LetterFileMessage
          key={replacementError.count}
          slot="letter-replacement-error"
          role="alert"
          text={replacementError.text}
        />
      )}

      <div className="flex flex-wrap gap-2 pt-1">
        {iconButtons.map(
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
        {textButtons
          .filter(({ isShown }) => isShown)
          .map(
            ({
              control,
              text,
              label,
              icon: ControlIcon,
              isDisabled,
              isOnlyForTouch = false,
              onClick,
            }) => (
              <Button
                key={control}
                id={getLetterFileControlId(id, control)}
                type="button"
                variant="outline"
                size="sm"
                className={
                  isOnlyForTouch ? "hidden pointer-coarse:inline-flex" : ""
                }
                aria-label={label}
                aria-describedby={
                  isPhoto &&
                  !canDrawPictures &&
                  (control === "rotate" || control === "cut")
                    ? hintId
                    : undefined
                }
                disabled={isLocked || isDisabled}
                onClick={onClick}
              >
                <ControlIcon aria-hidden="true" data-icon="inline-start" />
                {text}
              </Button>
            ),
          )}
      </div>
    </li>
  );
}
