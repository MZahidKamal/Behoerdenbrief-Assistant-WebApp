/**
 * Shared helpers of the form fields (UI_DESIGN §11, §12): the ids that
 * describe a field, and the mousedown fix of the form buttons
 * (MEMORY D-240).
 */
import type { MouseEvent as ReactMouseEvent } from "react";

/**
 * Join the ids of the texts that describe a field, or give undefined.
 *
 * @param descriptionIds - The ids; `false` stands for a text that is not
 *   shown.
 * @returns The ids joined with a space, or undefined when none is shown.
 */
export function joinDescriptionIds(
  descriptionIds: Array<string | false>,
): string | undefined {
  const presentIds = descriptionIds.filter(
    (descriptionId): descriptionId is string => descriptionId !== false,
  );
  return presentIds.length > 0 ? presentIds.join(" ") : undefined;
}

/**
 * Keep the focus in the field while the mouse is down on a form button.
 * Without this, the field's blur check can show an error line that moves
 * the button before the mouse goes up, so the click is lost (MEMORY D-240).
 *
 * @param mouseDownEvent - The mousedown event of the button.
 */
export function keepFieldFocusOnMouseDown(
  mouseDownEvent: ReactMouseEvent<HTMLButtonElement>,
) {
  mouseDownEvent.preventDefault();
}
