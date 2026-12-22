import { CircleCheck, Info } from "lucide-react";

import { cn } from "@/lib/class-name-merge";

/** Props of {@link ProfileStatusRegion}. */
export type ProfileStatusRegionProps = {
  /** The text of the last result, or undefined for none. */
  text?: string;
  /** "success" after a change, "neutral" when nothing was changed. */
  kind?: "success" | "neutral";
  /** The space above the text; use the `not-empty:` variant. */
  className?: string;
};

/**
 * The status region of a profile section (S-13 v2.3 spec.md §2): the
 * result of the last change with an icon. Always render it, also without a
 * text and while a form is open: a screen reader announces only a change
 * inside a region that it knows already. It lies only on a card, because
 * --success has too little contrast on the aurora field (MEMORY D-321).
 *
 * @param props - See {@link ProfileStatusRegionProps}.
 * @returns The status region.
 */
export function ProfileStatusRegion({
  text,
  kind = "success",
  className,
}: ProfileStatusRegionProps) {
  const StatusIcon = kind === "success" ? CircleCheck : Info;
  return (
    <p role="status" className={cn("text-small", className)}>
      {text !== undefined && (
        <span
          className={cn(
            "inline-flex gap-1.5",
            kind === "success" ? "text-success" : "text-muted-foreground",
          )}
        >
          <StatusIcon aria-hidden="true" className="mt-px size-[15px] shrink-0" />
          {text}
        </span>
      )}
    </p>
  );
}
