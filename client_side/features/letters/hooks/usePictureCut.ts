/**
 * Hook for the cut that the user makes in the dialog (T-238; PRD U-06). The
 * photo in the list changes only when the user applies the cut.
 */
import { useRef, useState, type PointerEvent } from "react";

import {
  changeCutSide,
  emptyPictureCut,
  type PictureCut,
  type PictureSide,
} from "@/features/letters/letter-picture-edit";

/** A corner of the frame: the two sides that it changes. */
export type CutCorner = {
  verticalSide: "top" | "bottom";
  horizontalSide: "left" | "right";
};

/**
 * Give the place of a corner on the picture.
 *
 * @param cut - The cut.
 * @param corner - The corner.
 * @returns The distance from the left and from the top, in percent.
 */
export function getCornerPlace(
  cut: PictureCut,
  { verticalSide, horizontalSide }: CutCorner,
): { x: number; y: number } {
  return {
    x: horizontalSide === "left" ? cut.left : 100 - cut.right,
    y: verticalSide === "top" ? cut.top : 100 - cut.bottom,
  };
}

/**
 * Give the cut of the dialog and the ways to change it.
 *
 * @param initialCut - The cut that the photo has now.
 * @returns The cut, the ref of the picture frame and the actions.
 */
export function usePictureCut(initialCut: PictureCut) {
  const [cut, setCut] = useState(initialCut);
  const frameRef = useRef<HTMLDivElement>(null);
  // The pointer that holds a corner, and how far it is beside the corner,
  // so the corner does not jump when it is taken.
  const grabRef = useRef<{ pointerId: number; x: number; y: number }>(null);

  /** Give the place of the pointer on the picture in percent. */
  function getPointerPlace({ clientX, clientY }: PointerEvent): {
    x: number;
    y: number;
  } {
    const frame = frameRef.current?.getBoundingClientRect() ?? new DOMRect();
    return {
      x: ((clientX - frame.left) / frame.width) * 100,
      y: ((clientY - frame.top) / frame.height) * 100,
    };
  }

  function releaseCorner(event: PointerEvent): void {
    if (grabRef.current?.pointerId === event.pointerId) {
      grabRef.current = null;
    }
  }

  return {
    cut,
    frameRef,

    /** Change one side with its slider. */
    changeSide(side: PictureSide, percent: number): void {
      setCut((oldCut) => changeCutSide(oldCut, side, percent));
    },

    /** Keep the whole picture. */
    resetCut(): void {
      setCut(emptyPictureCut);
    },

    /** Give the event handlers to drag a corner with mouse or finger. */
    getCornerHandlers(corner: CutCorner) {
      return {
        onPointerDown(event: PointerEvent<HTMLElement>): void {
          if (event.button !== 0 || grabRef.current !== null) {
            return;
          }
          event.currentTarget.setPointerCapture(event.pointerId);
          const pointerPlace = getPointerPlace(event);
          const cornerPlace = getCornerPlace(cut, corner);
          grabRef.current = {
            pointerId: event.pointerId,
            x: pointerPlace.x - cornerPlace.x,
            y: pointerPlace.y - cornerPlace.y,
          };
        },
        onPointerMove(event: PointerEvent<HTMLElement>): void {
          const grab = grabRef.current;
          if (grab?.pointerId !== event.pointerId) {
            return;
          }
          const pointerPlace = getPointerPlace(event);
          const x = pointerPlace.x - grab.x;
          const y = pointerPlace.y - grab.y;
          const { verticalSide, horizontalSide } = corner;
          setCut((oldCut) =>
            changeCutSide(
              changeCutSide(
                oldCut,
                verticalSide,
                verticalSide === "top" ? y : 100 - y,
              ),
              horizontalSide,
              horizontalSide === "left" ? x : 100 - x,
            ),
          );
        },
        onPointerUp: releaseCorner,
        onPointerCancel: releaseCorner,
        onLostPointerCapture: releaseCorner,
      };
    },
  };
}
