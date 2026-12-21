import { CircleAlert } from "lucide-react";
import type * as React from "react";

import { cn } from "@/lib/class-name-merge";

/** Props of {@link Field}: all `div` props and the row flag. */
export type FieldProps = React.ComponentProps<"div"> & {
  /** True when the field shares a row with other fields (FieldRow). */
  isInFieldRow?: boolean;
};

/**
 * One form field: label, then input, then the messages, 6px apart
 * (Design System v2.1 spec.md §3.4 "Field structure"). In a FieldRow the
 * field spans three subgrid rows from 768px, and its label sits at the
 * bottom of its row, so the inputs of the row stay on one line when a
 * label wraps (spec.md §3.4 "Field rows").
 *
 * @param props - See {@link FieldProps}.
 * @returns The field element.
 */
export function Field({ isInFieldRow = false, className, ...props }: FieldProps) {
  return (
    <div
      data-slot="field"
      className={cn(
        // min-w-0 keeps a long Bengali label from widening a grid column.
        "flex min-w-0 flex-col gap-1.5",
        // In a row the 6px are margins, not the subgrid row gap: a row gap
        // would stay above an empty messages row, and a gap that differs
        // from the row's adds space under the row (reviewer decision).
        isInFieldRow &&
          "md:row-span-3 md:grid md:grid-rows-subgrid md:gap-y-0 md:[&>*+*]:mt-1.5 md:[&>label]:self-end",
        className,
      )}
      {...props}
    />
  );
}

/**
 * A row of fields that share one line from 768px; the caller gives the
 * columns, for example `md:grid-cols-2`. 16px between the fields; from
 * 768px no row gap, so it equals the row gap of its subgrid fields.
 *
 * @param props - All `div` props.
 * @returns The row element.
 */
export function FieldRow({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="field-row"
      className={cn("grid gap-4 md:gap-y-0", className)}
      {...props}
    />
  );
}

/**
 * The hint of a field: 12/16 px at weight 300 in --subtle-foreground; the
 * text-caption token gives Bengali its 20px line.
 *
 * @param props - All `p` props.
 * @returns The hint element.
 */
export function FieldHint({ className, ...props }: React.ComponentProps<"p">) {
  return (
    <p
      data-slot="field-hint"
      className={cn("text-caption font-light text-subtle-foreground", className)}
      {...props}
    />
  );
}

/**
 * The error of a field: 12px text in --destructive with a 13px
 * circle-alert icon before it (design.html, field error). The icon is
 * decoration; the text says the error.
 *
 * @param props - All `p` props; the children are the error text.
 * @returns The error element.
 */
export function FieldError({
  className,
  children,
  ...props
}: React.ComponentProps<"p">) {
  return (
    <p
      data-slot="field-error"
      className={cn(
        "flex items-center gap-1.5 text-caption text-destructive",
        className,
      )}
      {...props}
    >
      <CircleAlert aria-hidden="true" className="size-[13px] shrink-0" />
      {children}
    </p>
  );
}

/** Props of {@link FieldMessages}. */
export type FieldMessagesProps = {
  /** The id of the error text; the input names it first. */
  errorId?: string;
  /** The error text, when the field has an error. */
  errorText?: string;
  /** The id of the hint; the input names it after the error. */
  hintId?: string;
  /** The hint text, when the field has a hint. */
  hintText?: string;
};

/**
 * The messages under an input: the error first, then the hint, 4px apart
 * (design.html `.msgs`). Without both it renders nothing, so no gap stays
 * under the input.
 *
 * @param props - See {@link FieldMessagesProps}.
 * @returns The messages, or null.
 */
export function FieldMessages({
  errorId,
  errorText,
  hintId,
  hintText,
}: FieldMessagesProps) {
  if (errorText === undefined && hintText === undefined) {
    return null;
  }
  return (
    <div data-slot="field-messages" className="flex flex-col gap-1">
      {errorText !== undefined && <FieldError id={errorId}>{errorText}</FieldError>}
      {hintText !== undefined && <FieldHint id={hintId}>{hintText}</FieldHint>}
    </div>
  );
}
