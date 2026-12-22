/**
 * The logo mark of logo v1.0 (Snap) in the site header, with the spark of
 * its motion. The bubbles come from LogoMarkShapes.
 */
import {
  LogoMarkGradient,
  LowerBubbleShapes,
  UpperBubbleShape,
} from "@/components/ui/LogoMarkShapes";

// The spark on the 32 × 32 grid of logo v1.0.
const sparkPath = "M25 4.2l.7 1.9 1.9.7-1.9.7-.7 1.9-.7-1.9-1.9-.7 1.9-.7Z";

// The fly-in of both bubbles in the "once" motion (logo v1.0 spec.md §3):
// 1s, then each animation keeps its end state, so the mark stands still.
const flyInTiming = {
  calcMode: "spline",
  keyTimes: "0;1",
  keySplines: ".2 .7 .2 1",
  dur: "1s",
  fill: "freeze",
} as const;

/**
 * The 32px logo mark next to the app name, decorative there
 * (`aria-hidden`, logo v1.0 spec.md §4). It plays the "once" motion on
 * load and never the loop. CSS cannot stop an SVG animation, so the page
 * holds two copies: the moving one, and the still one that shows in its
 * place with "reduce motion" (logo v1.0 spec.md §3). No script is needed,
 * so the server render already shows the right copy.
 *
 * @returns The two copies of the mark.
 */
export function SiteHeaderLogoMark() {
  return (
    <>
      <svg
        data-logo-mark="once"
        width="32"
        height="32"
        viewBox="0 0 32 32"
        aria-hidden="true"
        className="shrink-0 brand-glow motion-reduce:hidden"
      >
        <LogoMarkGradient gradientId="site-header-logo-gradient-once" />
        {/* The two bubbles fly in from top left and bottom right. */}
        <g>
          <animateTransform
            attributeName="transform"
            type="translate"
            values="-7 -5;0 0"
            {...flyInTiming}
          />
          <animate attributeName="opacity" values="0;1" dur=".6s" fill="freeze" />
          <UpperBubbleShape gradientId="site-header-logo-gradient-once" />
        </g>
        <g>
          <animateTransform
            attributeName="transform"
            type="translate"
            values="7 5;0 0"
            {...flyInTiming}
          />
          <animate attributeName="opacity" values="0;1" dur=".6s" fill="freeze" />
          <LowerBubbleShapes gradientId="site-header-logo-gradient-once" />
        </g>
        {/* One ripple of --brand-sky from the joint, then the spark. */}
        <circle
          cx="9"
          cy="16"
          r="1"
          fill="none"
          style={{ stroke: "var(--brand-sky)" }}
          strokeWidth="1"
          opacity="0"
        >
          <animate
            attributeName="r"
            values="1;9"
            begin=".9s"
            dur=".7s"
            fill="freeze"
          />
          <animate
            attributeName="opacity"
            values=".9;0"
            begin=".9s"
            dur=".7s"
            fill="freeze"
          />
        </circle>
        <path d={sparkPath} style={{ fill: "var(--brand-amber)" }} opacity="0">
          <animate
            attributeName="opacity"
            values="0;1"
            begin="1s"
            dur=".5s"
            fill="freeze"
          />
        </path>
      </svg>
      {/* The end state of the motion: the ripple is gone, the spark stays. */}
      <svg
        data-logo-mark="still"
        width="32"
        height="32"
        viewBox="0 0 32 32"
        aria-hidden="true"
        className="hidden shrink-0 brand-glow motion-reduce:block"
      >
        <LogoMarkGradient gradientId="site-header-logo-gradient-still" />
        <UpperBubbleShape gradientId="site-header-logo-gradient-still" />
        <LowerBubbleShapes gradientId="site-header-logo-gradient-still" />
        <path d={sparkPath} style={{ fill: "var(--brand-amber)" }} />
      </svg>
    </>
  );
}
