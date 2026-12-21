/**
 * The logo mark of logo v1.0 (Snap) in the site header: two speech
 * bubbles that form a B (logo v1.0 spec.md §2). The shapes are copied from
 * the inline SVG of site-header v2.1 design.html, which carries no
 * provenance metadata (the files in docs/design/logo/v1.0/svg/ do).
 */

// The shapes on the 32 × 32 grid of logo v1.0.
const upperBubblePath = "M9 16V8.6A2.6 2.6 0 0 1 11.6 6h5.4a5 5 0 0 1 0 10Z";
const lowerBubblePath = "M9 16h10.2a5.5 5.5 0 0 1 0 11H12.4L8 29.6V16Z";
const textLinePath = "M12.6 21.5h4.6";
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

type LogoMarkPartProps = {
  /** The id of the gradient of this copy of the mark. */
  gradientId: string;
};

/**
 * The line gradient of the mark: --brand-indigo, --brand-sky,
 * --brand-amber.
 *
 * @param props - The id of the gradient.
 * @returns The gradient definition.
 */
function LogoMarkGradient({ gradientId }: LogoMarkPartProps) {
  return (
    <defs>
      <linearGradient
        id={gradientId}
        x1="8"
        y1="6"
        x2="25"
        y2="29.6"
        gradientUnits="userSpaceOnUse"
      >
        <stop offset="0" style={{ stopColor: "var(--brand-indigo)" }} />
        <stop offset="0.55" style={{ stopColor: "var(--brand-sky)" }} />
        <stop offset="1" style={{ stopColor: "var(--brand-amber)" }} />
      </linearGradient>
    </defs>
  );
}

/**
 * The upper bubble: the letter from the authority.
 *
 * @param props - The id of the gradient.
 * @returns The bubble path.
 */
function UpperBubbleShape({ gradientId }: LogoMarkPartProps) {
  return (
    <path
      d={upperBubblePath}
      fill="none"
      stroke={`url(#${gradientId})`}
      strokeWidth="2.2"
      strokeLinejoin="round"
    />
  );
}

/**
 * The lower bubble with its tail (the answer in Bengali), its text line
 * and the amber deadline point.
 *
 * @param props - The id of the gradient.
 * @returns The bubble shapes.
 */
function LowerBubbleShapes({ gradientId }: LogoMarkPartProps) {
  return (
    <>
      <path
        d={lowerBubblePath}
        fill="none"
        stroke={`url(#${gradientId})`}
        strokeWidth="2.2"
        strokeLinejoin="round"
      />
      <path
        d={textLinePath}
        style={{ stroke: "var(--foreground)" }}
        strokeWidth="1.8"
        strokeLinecap="round"
        opacity=".85"
      />
      <circle cx="20.4" cy="21.5" r="1.5" style={{ fill: "var(--brand-amber)" }} />
    </>
  );
}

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
