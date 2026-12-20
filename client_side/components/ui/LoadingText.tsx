import { LoaderCircle } from "lucide-react";

/** Props of {@link LoadingText}. */
export type LoadingTextProps = {
  /** The text from the message files, for example "Checking your login …". */
  text: string;
};

/**
 * A loading text with a spinner (Design System v1.1, design.html
 * "Loading text"). `role="status"` lets a screen reader read the text
 * without moving the focus.
 *
 * @param props - See {@link LoadingTextProps}.
 * @returns The loading text element.
 */
export function LoadingText({ text }: LoadingTextProps) {
  return (
    <p
      role="status"
      className="flex items-center gap-2.5 text-body text-muted-foreground"
    >
      {text}
      {/* design.html: the 16px spinner in --accent-text comes after the
          text. It is decoration; it stands still with reduce motion
          (spec.md §5.6). */}
      <LoaderCircle
        aria-hidden="true"
        className="size-4 shrink-0 animate-spin text-accent-text motion-reduce:animate-none"
      />
    </p>
  );
}
