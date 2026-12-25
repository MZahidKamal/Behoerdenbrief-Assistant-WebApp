/**
 * Hook to change the order of the files by dragging a handle (PRD U-05). It
 * uses pointer events, so it works with a mouse and with a finger, and the
 * browser never takes the drag for a dropped file. The buttons "up" and
 * "down" are the way without dragging (UI_DESIGN §12).
 */
import { useEffect, useRef, useState, type PointerEvent } from "react";

// Near the top and the bottom of the window the page scrolls by itself.
const scrollZonePixels = 80;
const scrollStepPixels = 8;

/** A running drag. */
export type LetterFileDrag = {
  /** The dragged file. */
  entryId: string;
  /** How far the file is away from its place, in pixels. */
  offset: number;
  /** The place that the file gets when it is dropped now. */
  newIndex: number;
};

/**
 * Give the running drag and the function that starts one. During a drag the
 * list keeps its order; Escape and a refused touch leave everything as it
 * was.
 *
 * @param isDisabled - True when the list cannot change; it ends a drag.
 * @param onDrop - Called with the file and its new place.
 * @returns The ref for the list, the drag and the handler for a handle.
 */
export function useLetterFileDrag(
  isDisabled: boolean,
  onDrop: (entryId: string, newIndex: number) => void,
) {
  const listRef = useRef<HTMLOListElement>(null);
  const [drag, setDrag] = useState<LetterFileDrag | null>(null);
  // Ends the running drag without a change; null without one.
  const cancelDragRef = useRef<(() => void) | null>(null);

  // The clean-up runs when the list gets locked during a drag, when the page
  // is left and when all files are deleted.
  useEffect(
    () => () => {
      cancelDragRef.current?.();
    },
    [isDisabled],
  );

  function startDrag(
    event: PointerEvent<HTMLElement>,
    entryId: string,
    oldIndex: number,
  ): void {
    const list = listRef.current;
    if (
      isDisabled ||
      list === null ||
      event.button !== 0 ||
      !event.isPrimary ||
      cancelDragRef.current !== null
    ) {
      return;
    }
    const handle = event.currentTarget;
    const { pointerId } = event;
    handle.setPointerCapture(pointerId);

    // All places count from the top of the page, so scrolling changes none.
    const rowCenters = Array.from(list.children, (row) => {
      const { top, height } = row.getBoundingClientRect();
      return top + height / 2 + window.scrollY;
    });
    const startY = event.clientY + window.scrollY;
    let pointerY = event.clientY;
    let newIndex = oldIndex;
    let animationFrame: number | undefined;

    function showDrag(): void {
      // The file stays inside the list, so the page does not get longer.
      const rowCenter = Math.min(
        Math.max(
          rowCenters[oldIndex] + pointerY + window.scrollY - startY,
          rowCenters[0] - 1,
        ),
        rowCenters[rowCenters.length - 1] + 1,
      );
      newIndex = rowCenters.filter(
        (otherCenter, index) => index !== oldIndex && otherCenter < rowCenter,
      ).length;
      setDrag({ entryId, offset: rowCenter - rowCenters[oldIndex], newIndex });
    }

    function scrollNearEdge(): void {
      const isNearTop = pointerY < scrollZonePixels;
      const isNearBottom = pointerY > window.innerHeight - scrollZonePixels;
      if (isNearTop || isNearBottom) {
        window.scrollBy({
          top: isNearTop ? -scrollStepPixels : scrollStepPixels,
          behavior: "instant",
        });
        showDrag();
      }
      animationFrame = requestAnimationFrame(scrollNearEdge);
    }

    function handleMove(moveEvent: globalThis.PointerEvent): void {
      if (moveEvent.pointerId === pointerId) {
        pointerY = moveEvent.clientY;
        showDrag();
        animationFrame ??= requestAnimationFrame(scrollNearEdge);
      }
    }

    function endDrag(): void {
      cancelDragRef.current = null;
      if (animationFrame !== undefined) {
        cancelAnimationFrame(animationFrame);
      }
      handle.removeEventListener("pointermove", handleMove);
      handle.removeEventListener("pointerup", handleUp);
      handle.removeEventListener("pointercancel", handleCancel);
      handle.removeEventListener("lostpointercapture", handleCancel);
      window.removeEventListener("keydown", handleKey);
      setDrag(null);
    }

    function handleUp(upEvent: globalThis.PointerEvent): void {
      if (upEvent.pointerId === pointerId) {
        endDrag();
        onDrop(entryId, newIndex);
      }
    }

    function handleCancel(cancelEvent: globalThis.PointerEvent): void {
      if (cancelEvent.pointerId === pointerId) {
        endDrag();
      }
    }

    function handleKey(keyEvent: KeyboardEvent): void {
      if (keyEvent.key === "Escape") {
        endDrag();
      }
    }

    cancelDragRef.current = endDrag;
    handle.addEventListener("pointermove", handleMove);
    handle.addEventListener("pointerup", handleUp);
    handle.addEventListener("pointercancel", handleCancel);
    handle.addEventListener("lostpointercapture", handleCancel);
    window.addEventListener("keydown", handleKey);
  }

  return { listRef, drag, startDrag };
}
