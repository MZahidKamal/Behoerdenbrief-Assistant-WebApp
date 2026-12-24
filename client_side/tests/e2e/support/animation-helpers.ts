import type { Locator } from "@playwright/test";

// How long a motion may take before the test fails. It is no waiting time:
// the wait ends as soon as nothing moves. The longest motion of the app
// that ends by itself takes 4.8 seconds (the letter on the 404 page).
const defaultLimitInMilliseconds = 10_000;

/**
 * Wait until an element has its final look: no animation or transition in
 * it is running or about to start (MEMORY K-104). An animation without an
 * end (skeleton, spinner) is left out, and a cancelled one counts as ended.
 *
 * Playwright calls a menu visible already at opacity 0. Base UI first puts
 * it on the page with `data-starting-style` and takes the attribute away
 * one frame later; only then the fade starts. So the wait looks at every
 * frame, and it ends only after three frames in a row without a motion.
 *
 * @param element - The element, for example the open menu, or `html` for
 *   the whole page.
 * @param limitInMilliseconds - The longest time a motion may take.
 * @throws Error with the names of the motions that go on after the limit.
 */
export async function waitForAnimationsToEnd(
  element: Locator,
  limitInMilliseconds: number = defaultLimitInMilliseconds,
): Promise<void> {
  await element.evaluate(async (rootElement, limit) => {
    const startingStyleSelector = "[data-starting-style]";
    const describeElement = (movingElement: Element | null | undefined) => {
      const slotName = movingElement?.getAttribute("data-slot");
      return `${movingElement?.localName}${slotName ? ` "${slotName}"` : ""}`;
    };

    /** Name every motion that is running or about to start. */
    const getMotions = (): string[] => {
      // A menu that is gone has nothing left to wait for.
      if (!rootElement.isConnected) {
        return [];
      }
      const startingElements = [
        ...(rootElement.matches(startingStyleSelector) ? [rootElement] : []),
        ...rootElement.querySelectorAll(startingStyleSelector),
      ];
      const runningAnimations = rootElement
        .getAnimations({ subtree: true })
        .filter(
          (animation) =>
            animation.playState === "running" &&
            animation.effect?.getComputedTiming().endTime !== Infinity,
        );
      return [
        ...startingElements.map(
          (startingElement) => `start of ${describeElement(startingElement)}`,
        ),
        ...runningAnimations.map((animation) => {
          const motionName =
            animation instanceof CSSAnimation
              ? animation.animationName
              : animation instanceof CSSTransition
                ? animation.transitionProperty
                : "animation";
          const movingElement =
            animation.effect instanceof KeyframeEffect
              ? animation.effect.target
              : null;
          return `${motionName} on ${describeElement(movingElement)}`;
        }),
      ];
    };

    const startTime = performance.now();
    let quietFrameCount = 0;
    while (quietFrameCount < 3) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
      const motions = getMotions();
      quietFrameCount = motions.length === 0 ? quietFrameCount + 1 : 0;
      if (motions.length > 0 && performance.now() - startTime > limit) {
        throw new Error(
          `Still moving after ${limit} ms: ${motions.join(", ")}`,
        );
      }
    }
  }, limitInMilliseconds);
}
