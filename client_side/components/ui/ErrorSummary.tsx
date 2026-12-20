import type * as React from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

/** One entry of the error summary: a link to the field with the error. */
export type ErrorSummaryItem = {
  /** The id of the element the link leads to, without "#". */
  targetId: string;
  /** The text of the link, for example "Email: Please fill in this field." */
  text: string;
};

/** Props of {@link ErrorSummary}. */
export type ErrorSummaryProps = {
  /** The title, for example "Please fix the following:". */
  title: string;
  /** The errors in the order of the form. */
  items: ErrorSummaryItem[];
  /** The form moves the focus here after a failed submit. */
  ref?: React.Ref<HTMLDivElement>;
};

/**
 * The error summary at the top of a form after a failed submit
 * (UI_DESIGN §11; Design System v1.1, spec.md §3). It is the error Alert
 * with a 2px border, and one link per field. The form decides when it shows
 * and moves the focus to it; `tabIndex` -1 lets a script focus it, but not
 * the Tab key.
 *
 * @param props - See {@link ErrorSummaryProps}.
 * @returns The error summary element.
 */
export function ErrorSummary({ title, items, ref }: ErrorSummaryProps) {
  return (
    <Alert
      variant="error"
      ref={ref}
      tabIndex={-1}
      className="gap-x-2.5 gap-y-2 border-2 border-destructive px-[18px] py-4"
    >
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        {/* The list starts under the title; the bullets hang into the
            icon column, as in design.html. */}
        <ul className="flex list-disc flex-col gap-0.5 pl-0">
          {items.map(({ targetId, text }) => (
            <li key={targetId}>
              {/* The 13px text-small line is 18px; inline-block with a
                  24px line gives each link the 24px target size of
                  WCAG 2.2 AA (MEMORY D-298). */}
              <a
                href={`#${targetId}`}
                className="inline-block leading-6 text-destructive underline underline-offset-2"
              >
                {text}
              </a>
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}
