/**
 * The focus after a "Try again" button that vanishes with its error
 * (SCREENS §2.3): without a rule the browser gives the focus to the body,
 * and a keyboard user starts at the top of the page again.
 */

/**
 * Load a query again. After a success the retry button is gone, so another
 * element takes the focus, unless the user went on to another element.
 *
 * @param refetch - The `refetch` function of the query.
 * @param retryButtonId - The id of the "Try again" button.
 * @param nextFocusId - The id of the element that takes the focus, for
 *   example the page title with `tabIndex` -1.
 */
export async function retryAndMoveFocus(
  refetch: () => Promise<{ isSuccess: boolean }>,
  retryButtonId: string,
  nextFocusId: string,
): Promise<void> {
  const { isSuccess } = await refetch();
  const focusedElement = document.activeElement;
  // Without the button, the browser gives the focus to the body.
  const isFocusOnButton =
    focusedElement === document.body || focusedElement?.id === retryButtonId;
  if (isSuccess && isFocusOnButton) {
    document.getElementById(nextFocusId)?.focus();
  }
}
