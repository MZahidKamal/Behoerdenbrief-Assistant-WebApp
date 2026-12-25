/**
 * Hook that takes files dropped on one part of the page (PRD U-03). A file
 * dropped beside it is ignored: without this, the browser would open the
 * file in place of the page.
 */
import { useEffect, type DragEvent } from "react";

/** Tell whether a drag brings files, and not, for example, a marked text. */
function hasFiles(dataTransfer: DataTransfer | null): boolean {
  return dataTransfer !== null && dataTransfer.types.includes("Files");
}

/**
 * Give the event handlers of the drop zone, and guard the rest of the page
 * while it is shown.
 *
 * @param isDisabled - True when the zone takes no files now.
 * @param onFilesDropped - Called with the dropped files.
 * @returns The props of the zone element.
 */
export function useFileDrop(
  isDisabled: boolean,
  onFilesDropped: (files: File[]) => void,
) {
  useEffect(() => {
    // The zone handles its events first and marks them as handled.
    function refuseDrag(event: globalThis.DragEvent) {
      if (event.defaultPrevented || !hasFiles(event.dataTransfer)) {
        return;
      }
      event.preventDefault();
      if (event.dataTransfer !== null) {
        event.dataTransfer.dropEffect = "none";
      }
    }

    window.addEventListener("dragover", refuseDrag);
    window.addEventListener("drop", refuseDrag);
    return () => {
      window.removeEventListener("dragover", refuseDrag);
      window.removeEventListener("drop", refuseDrag);
    };
  }, []);

  return {
    onDragOver(event: DragEvent<HTMLElement>) {
      if (!isDisabled && hasFiles(event.dataTransfer)) {
        event.preventDefault();
        event.dataTransfer.dropEffect = "copy";
      }
    },
    onDrop(event: DragEvent<HTMLElement>) {
      if (!isDisabled && hasFiles(event.dataTransfer)) {
        event.preventDefault();
        onFilesDropped(Array.from(event.dataTransfer.files));
      }
    },
  };
}
