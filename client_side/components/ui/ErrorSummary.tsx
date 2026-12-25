import type * as React from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

/** One entry of the error summary: a link to the field with the error. */
export type ErrorSummaryItem = {
  /** The id of the element the link leads to, without "#". */
  targetId: string;
  /**
   * The text of the link, for example "Email: Please fill in this field.";
   * German words inside it can be marked with `lang="de"`.
   */
  text: React.ReactNode;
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
 * (UI_DESIGN §11; design.html, error summary). It is the error Alert with
 * a stronger 1px inner ring at 45 %, and one link per field. The form
 * decides when it shows and moves the focus to it; `tabIndex` -1 lets a
 * script focus it, but not the Tab key.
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
      className="gap-x-2 gap-y-2 shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--destructive)_45%,transparent)]"
    >
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        {/* design.html: the list text starts 42px from the inner edge
            (16px icon, 8px gap, 18px), with red bullets. */}
        <ul className="flex list-disc flex-col gap-0.5 pl-[18px] text-destructive">
          {items.map(({ targetId, text }) => (
            <li key={targetId} className="leading-6">
              {/* The 13px text-small line is 18px; inline-block with a
                  24px line gives each link the 24px target size of
                  WCAG 2.2 AA (MEMORY D-298), and 44px on touch screens
                  (DESIGN_HANDOFF §5). An inline-block passes on the baseline
                  of its last line, and the bullet follows it; align-top
                  leaves the bullet on the 24px line of the entry, beside the
                  first line of the link (MEMORY K-83). */}
              <a
                href={`#${targetId}`}
                className="inline-block align-top leading-6 text-destructive underline decoration-destructive/45 underline-offset-3 pointer-coarse:min-h-11"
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
