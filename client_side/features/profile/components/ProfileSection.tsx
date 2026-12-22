import type { ReactNode } from "react";

import { Card } from "@/components/ui/card";

/** Props of {@link ProfileSheet}. */
export type ProfileSheetProps = {
  /** The sections of the sheet, each a {@link ProfileSection}. */
  children: ReactNode;
};

/**
 * The glass sheet of the profile page (S-13 v2.3 spec.md §2). It has no
 * padding of its own, so the line between two sections goes from edge to
 * edge.
 *
 * @param props - See {@link ProfileSheetProps}.
 * @returns The sheet element.
 */
export function ProfileSheet({ children }: ProfileSheetProps) {
  return (
    <Card variant="glass" className="gap-0 py-0">
      {children}
    </Card>
  );
}

/** Props of {@link ProfileSection}. */
export type ProfileSectionProps = {
  /** The id of the title; it also names the section. */
  titleId: string;
  /** The section title from the message files. */
  title: string;
  /** The text under the title. */
  text?: string;
  /** The button and the status region under the text. */
  actions?: ReactNode;
  /** The content column. */
  children: ReactNode;
};

/**
 * One section of the profile sheet: a title column and the content. They
 * stand above each other, and side by side from 1024px (S-13 v2.3
 * design.html `sheet-sec`).
 *
 * @param props - See {@link ProfileSectionProps}.
 * @returns The section element.
 */
export function ProfileSection({
  titleId,
  title,
  text,
  actions,
  children,
}: ProfileSectionProps) {
  return (
    <section
      aria-labelledby={titleId}
      className="grid gap-5 p-6 md:p-8 lg:grid-cols-[minmax(0,300px)_minmax(0,1fr)] lg:gap-x-10 lg:p-10 [section+&]:shadow-[inset_0_1px_0_var(--border)]"
    >
      {/* No gap here: the parts bring their own margin, so a hidden button
          and an empty status region take no space. */}
      <div className="min-w-0">
        <h2 id={titleId} className="text-h2 text-foreground">
          {title}
        </h2>
        {text !== undefined && (
          <p className="mt-2 text-body text-muted-foreground">{text}</p>
        )}
        {actions}
      </div>
      {children}
    </section>
  );
}
