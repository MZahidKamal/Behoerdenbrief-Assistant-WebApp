/**
 * Submit a form in the render order of a real browser.
 *
 * In a browser, the async part of a submit handler runs while
 * `window.event` is still the submit event, so React renders each state
 * update at once (sync priority). jsdom runs it after the event, when
 * `window.event` is empty, so React renders all updates together and a
 * render-order bug stays hidden. This helper keeps `window.event` set and
 * runs the updates outside `act`, as in a browser, until one macrotask
 * has passed.
 */
import { vi } from "vitest";

// The flag React reads to decide whether updates must be inside act.
type ReactActEnvironment = { IS_REACT_ACT_ENVIRONMENT?: boolean };

/**
 * Click the submit button and wait until the submit handler has finished.
 *
 * @param submitButton - The submit button of the form.
 */
export async function submitInBrowserOrder(
  submitButton: HTMLButtonElement,
): Promise<void> {
  const submitEvent = new Event("submit");
  const windowEventGetter = vi
    .spyOn(window, "event", "get")
    .mockReturnValue(submitEvent);
  const actEnvironment = globalThis as ReactActEnvironment;
  const previousActEnvironment = actEnvironment.IS_REACT_ACT_ENVIRONMENT;
  actEnvironment.IS_REACT_ACT_ENVIRONMENT = false;
  try {
    submitButton.click();
    await new Promise((resolve) => setTimeout(resolve, 0));
  } finally {
    actEnvironment.IS_REACT_ACT_ENVIRONMENT = previousActEnvironment;
    windowEventGetter.mockRestore();
  }
}
