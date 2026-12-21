/**
 * Check the field structure of Design System v2.1 `spec.md` §3.4 and
 * §3.5: label, then input, then the messages, the error first and the
 * hint after it; the input names the error, then the hint, with
 * `aria-describedby`.
 */
import { expect } from "vitest";

/** The ids of the messages of one field; a missing id means no message. */
export type FieldMessageIds = {
  /** The id of the error text, when the field shows an error. */
  errorId?: string;
  /** The id of the hint, when the field has one. */
  hintId?: string;
};

/**
 * Give an element by its id; it fails on its own assert when the element
 * is missing.
 *
 * @param elementId - The id of the element.
 * @returns The element.
 */
function getElementByIdOrFail(elementId: string): HTMLElement {
  const element = document.getElementById(elementId);
  expect(element, `element #${elementId}`).not.toBeNull();
  return element as HTMLElement;
}

/**
 * Tell whether the second element comes after the first in the document.
 *
 * @param firstElement - The element that should come first.
 * @param secondElement - The element that should come later.
 * @returns True when the second element follows the first.
 */
function comesAfter(firstElement: Node, secondElement: Node): boolean {
  return Boolean(
    firstElement.compareDocumentPosition(secondElement) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  );
}

/**
 * Check that the messages of a field come after its input, the error
 * before the hint, and that the input names the error, then the hint.
 *
 * @param inputElement - The input (or the checkbox) of the field.
 * @param fieldMessageIds - The ids of the error and the hint.
 */
export function expectFieldStructure(
  inputElement: HTMLElement,
  { errorId, hintId }: FieldMessageIds,
): void {
  const messageIds = [errorId, hintId].filter(
    (messageId): messageId is string => messageId !== undefined,
  );
  const messageOrder = messageIds.map((messageId) => ({
    messageId,
    isAfterInput: comesAfter(inputElement, getElementByIdOrFail(messageId)),
  }));
  expect(messageOrder).toEqual(
    messageIds.map((messageId) => ({ messageId, isAfterInput: true })),
  );
  if (errorId !== undefined && hintId !== undefined) {
    expect(
      comesAfter(
        getElementByIdOrFail(errorId),
        getElementByIdOrFail(hintId),
      ),
      "the hint comes after the error",
    ).toBe(true);
  }
  expect(inputElement.getAttribute("aria-describedby")).toBe(
    messageIds.join(" "),
  );
}
