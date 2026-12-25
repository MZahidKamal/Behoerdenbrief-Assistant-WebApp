"use client";

/**
 * The dialog to cut a photo (T-238; SCREENS S-10; PRD U-06): the photo with
 * a frame, four corners to drag, and four sliders for the keyboard and for
 * everyone who does not drag. A basic part (SCREENS §2.4).
 */
import { useTranslations } from "next-intl";
import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { ModalDialog } from "@/components/ui/ModalDialog";
import {
  getCornerPlace,
  usePictureCut,
  type CutCorner,
} from "@/features/letters/hooks/usePictureCut";
import {
  maximumCutPercent,
  pictureSides,
  type PictureCut,
  type PictureEdit,
} from "@/features/letters/letter-picture-edit";

const cutCorners: readonly CutCorner[] = [
  { verticalSide: "top", horizontalSide: "left" },
  { verticalSide: "top", horizontalSide: "right" },
  { verticalSide: "bottom", horizontalSide: "left" },
  { verticalSide: "bottom", horizontalSide: "right" },
];

const sideLabelKeys = {
  top: "cutTopLabel",
  right: "cutRightLabel",
  bottom: "cutBottomLabel",
  left: "cutLeftLabel",
} as const;

/** Props of {@link LetterCutDialog}. */
export type LetterCutDialogProps = {
  /** The place of the file in the list; the first is 1. */
  number: number;
  /** The address of the whole photo in the memory of the browser. */
  pictureUrl: string;
  /** The rotation and the cut that the photo has now. */
  edit: PictureEdit;
  /** Called with the new cut when the user applies it. */
  onApply: (cut: PictureCut) => void;
  /** Called when the user closes the dialog without a change. */
  onCancel: () => void;
};

/**
 * The open dialog for one photo.
 *
 * @param props - See {@link LetterCutDialogProps}.
 * @returns The dialog.
 */
export function LetterCutDialog({
  number,
  pictureUrl,
  edit,
  onApply,
  onCancel,
}: LetterCutDialogProps) {
  const translateUpload = useTranslations("letterUpload");
  const fieldId = useId();
  const { cut, frameRef, changeSide, resetCut, getCornerHandlers } =
    usePictureCut(edit.cut);
  // Width divided by height of the photo; null until it is loaded.
  const [photoRatio, setPhotoRatio] = useState<number | null>(null);
  const [isPictureBroken, setIsPictureBroken] = useState(false);
  const [resetCount, setResetCount] = useState(0);

  // A quarter turn swaps the sides. The picture itself is turned inside the
  // frame, so it is as wide as the frame is high.
  const isOnItsSide = edit.rotation === 90 || edit.rotation === 270;
  const frameRatio =
    photoRatio === null ? 1 : isOnItsSide ? 1 / photoRatio : photoRatio;

  return (
    <ModalDialog
      title={translateUpload("cutButtonLabel", { number })}
      description={translateUpload("cutText")}
      onClose={onCancel}
    >
      {isPictureBroken ? (
        <p role="alert" className="text-body text-destructive">
          {translateUpload("cutPictureBrokenText")}
        </p>
      ) : (
        // The space around the frame is for the half of each corner handle.
        <div className="px-6 py-6">
          <div
            ref={frameRef}
            data-slot="cut-frame"
            className="relative mx-auto select-none"
            style={{
              aspectRatio: frameRatio,
              width: `min(100%, ${frameRatio * 50}dvh)`,
            }}
          >
            <div className="absolute inset-0 overflow-hidden">
              {/* The picture is only in the memory of the browser, so the
                  image service of Next.js cannot load it. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={pictureUrl}
                alt={translateUpload("previewAlternativeText", { number })}
                draggable={false}
                className="absolute top-1/2 left-1/2 max-w-none"
                style={{
                  width: isOnItsSide ? `${100 / frameRatio}%` : "100%",
                  height: isOnItsSide ? `${100 * frameRatio}%` : "100%",
                  transform: `translate(-50%, -50%) rotate(${edit.rotation}deg)`,
                }}
                onLoad={({ currentTarget }) => {
                  setPhotoRatio(
                    currentTarget.naturalWidth / currentTarget.naturalHeight,
                  );
                }}
                onError={() => {
                  setIsPictureBroken(true);
                }}
              />
              {/* Its very large shadow makes the removed part dark. The
                  black line shows the edge of white paper, the white line
                  inside it shows the frame on a dark picture. */}
              <div
                data-slot="cut-kept-part"
                className="absolute border-2 border-black shadow-[0_0_0_9999px_rgb(0_0_0/0.65)] outline-2 -outline-offset-4 outline-white"
                style={{
                  top: `${cut.top}%`,
                  right: `${cut.right}%`,
                  bottom: `${cut.bottom}%`,
                  left: `${cut.left}%`,
                }}
              />
            </div>
            {/* Only for mouse and finger; the sliders do the same. */}
            {cutCorners.map((corner) => {
              const { x, y } = getCornerPlace(cut, corner);
              const isFallingCorner =
                (corner.verticalSide === "top") ===
                (corner.horizontalSide === "left");
              return (
                <span
                  key={`${corner.verticalSide}-${corner.horizontalSide}`}
                  aria-hidden="true"
                  data-slot={`cut-corner-${corner.verticalSide}-${corner.horizontalSide}`}
                  className={`absolute grid size-11 -translate-1/2 touch-none place-items-center ${
                    isFallingCorner ? "cursor-nwse-resize" : "cursor-nesw-resize"
                  }`}
                  style={{ left: `${x}%`, top: `${y}%` }}
                  {...getCornerHandlers(corner)}
                >
                  <span className="size-4 rounded-pill border-2 border-black bg-white" />
                </span>
              );
            })}
          </div>
        </div>
      )}

      {!isPictureBroken && (
        <div className="grid gap-x-5 gap-y-2 sm:grid-cols-2">
          {pictureSides.map((side) => {
            const percentText = translateUpload("cutPercentText", {
              percent: cut[side],
            });
            return (
              <div key={side} className="flex min-w-0 flex-col">
                <div className="flex justify-between gap-3 text-small text-foreground">
                  <label htmlFor={`${fieldId}-${side}`}>
                    {translateUpload(sideLabelKeys[side])}
                  </label>
                  <span aria-hidden="true">{percentText}</span>
                </div>
                <input
                  id={`${fieldId}-${side}`}
                  type="range"
                  min={0}
                  max={maximumCutPercent}
                  step={1}
                  value={cut[side]}
                  aria-valuetext={percentText}
                  className="h-11 w-full min-w-0 accent-primary"
                  onChange={({ target }) => {
                    changeSide(side, target.valueAsNumber);
                  }}
                />
              </div>
            );
          })}
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        {!isPictureBroken && (
          <>
            <Button type="button" onClick={() => onApply(cut)}>
              {translateUpload("applyButton")}
            </Button>
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                resetCut();
                setResetCount((count) => count + 1);
              }}
            >
              {translateUpload("resetButton")}
            </Button>
          </>
        )}
        <Button type="button" variant="outline" onClick={onCancel}>
          {translateUpload("cancelButton")}
        </Button>
      </div>
      <div role="status" data-slot="cut-status" className="sr-only">
        {resetCount > 0 && (
          <p key={resetCount}>{translateUpload("cutResetStatus")}</p>
        )}
      </div>
    </ModalDialog>
  );
}
