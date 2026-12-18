import { cn } from "@/lib/class-name-merge";
import type { ReactNode } from "react";

/**
 * Props of the flag icons.
 */
export type FlagIconProps = {
  /** Extra Tailwind classes, for example a size such as "size-4". */
  className?: string;
};

// The flags use their official colours, not our tokens: they are small
// pictures, not UI colours (UI_DESIGN §3.3 does not apply to them).
// Every flag is drawn in its real proportions and cut to a circle by
// this wrapper: the SVG covers the round box like a photo
// (xMidYMid slice), so no SVG ids are needed. The thin ring keeps the
// white parts visible on a white background.
function RoundFlag({
  viewBox,
  className,
  children,
}: {
  viewBox: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex size-5 shrink-0 overflow-hidden rounded-full ring-1 ring-border",
        className,
      )}
    >
      <svg
        viewBox={viewBox}
        preserveAspectRatio="xMidYMid slice"
        className="size-full"
        focusable="false"
      >
        {children}
      </svg>
    </span>
  );
}

/**
 * Round flag of the United Kingdom, shown next to "English" in the
 * language switch. Only decoration: hidden from screen readers, the
 * text label next to it names the language (MEMORY D-140).
 *
 * @param props - See {@link FlagIconProps}.
 * @returns The flag icon.
 */
export function UnitedKingdomFlagIcon({ className }: FlagIconProps) {
  // Blue field, white and red diagonal crosses, white and red upright
  // cross (proportions 1:2). At this size the red diagonals are drawn
  // centred, without the offset of the real flag.
  return (
    <RoundFlag viewBox="0 0 60 30" className={className}>
      <rect width="60" height="30" fill="#012169" />
      <path d="M0,0 L60,30 M60,0 L0,30" stroke="#FFFFFF" strokeWidth="6" />
      <path d="M0,0 L60,30 M60,0 L0,30" stroke="#C8102E" strokeWidth="2" />
      <path d="M30,0 V30 M0,15 H60" stroke="#FFFFFF" strokeWidth="10" />
      <path d="M30,0 V30 M0,15 H60" stroke="#C8102E" strokeWidth="6" />
    </RoundFlag>
  );
}

/**
 * Round flag of Bangladesh, shown next to "বাংলা" in the language
 * switch. Only decoration: hidden from screen readers, the text label
 * next to it names the language (MEMORY D-140).
 *
 * @param props - See {@link FlagIconProps}.
 * @returns The flag icon.
 */
export function BangladeshFlagIcon({ className }: FlagIconProps) {
  // Green field with a red disc (proportions 10:6). The disc is a little
  // nearer to the flagpole side, as in the real flag.
  return (
    <RoundFlag viewBox="0 0 20 12" className={className}>
      <rect width="20" height="12" fill="#006A4E" />
      <circle cx="9" cy="6" r="4" fill="#F42A41" />
    </RoundFlag>
  );
}
