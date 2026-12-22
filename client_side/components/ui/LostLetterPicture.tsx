/**
 * The picture of the not-found page (S-25 v2.1 spec.md): a letter with a
 * 404 postmark inside three rings with moving points, and a dotted thread.
 * It is only decoration. Next.js sends the not-found page with every
 * route, so the markup is short: colours, sizes and motion are in the
 * `lost-letter` utility (app/globals.css).
 */

// Not used by the logo, whose gradients are on the same page.
const edgeGradientId = "lost-letter-edge";
const edgeStroke = `url(#${edgeGradientId})`;

/**
 * Draw the lost letter, hidden from screen readers.
 *
 * @returns The picture element.
 */
export function LostLetterPicture() {
  return (
    <div
      aria-hidden="true"
      data-slot="lost-letter-picture"
      className="lost-letter"
    >
      <div>
        <i />
        <i />
        <i />
      </div>
      <svg viewBox="-60 -50 360 260" focusable="false">
        <linearGradient id={edgeGradientId} x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="var(--brand-indigo)" />
          <stop offset=".55" stopColor="var(--brand-sky)" />
          <stop offset="1" stopColor="var(--brand-amber)" />
        </linearGradient>
        <path
          className="lost-letter-thread"
          d="M-170 300C-90 250-120 185-40 175S80 225 110 140"
        />
        <circle className="lost-letter-thread-end" cx="-170" cy="300" r="5" />
        <g className="lost-letter-envelope">
          <g transform="rotate(-8 120 80)">
            <rect width="240" height="160" rx="14" stroke={edgeStroke} />
            <path d="M8 12L120 92L232 12" stroke={edgeStroke} />
            <path
              className="lost-letter-folds"
              d="M8 150L92 76M232 150L148 76"
            />
            <g
              className="lost-letter-stamp"
              transform="translate(176 26)rotate(12)"
            >
              <circle r="30" strokeDasharray="4 3" />
              <circle r="22" strokeWidth="1.5" />
              <text y="6">404</text>
            </g>
          </g>
        </g>
      </svg>
    </div>
  );
}
