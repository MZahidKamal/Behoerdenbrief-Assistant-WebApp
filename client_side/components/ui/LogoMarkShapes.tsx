/**
 * The shapes of the logo mark of logo v1.0 (Snap), shared by the site
 * header and the site footer: two speech bubbles that form a B (logo v1.0
 * spec.md §2). They are copied from the inline SVG of site-header v2.1
 * design.html, which carries no provenance metadata (the files in
 * docs/design/logo/v1.0/svg/ do).
 */

// The shapes on the 32 × 32 grid of logo v1.0.
const upperBubblePath = "M9 16V8.6A2.6 2.6 0 0 1 11.6 6h5.4a5 5 0 0 1 0 10Z";
const lowerBubblePath = "M9 16h10.2a5.5 5.5 0 0 1 0 11H12.4L8 29.6V16Z";
const textLinePath = "M12.6 21.5h4.6";

/** Props of every part of the logo mark. */
export type LogoMarkPartProps = {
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
export function LogoMarkGradient({ gradientId }: LogoMarkPartProps) {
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
export function UpperBubbleShape({ gradientId }: LogoMarkPartProps) {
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
export function LowerBubbleShapes({ gradientId }: LogoMarkPartProps) {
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
