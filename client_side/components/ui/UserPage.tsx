import type { ReactNode } from "react";

import { splitTitleAtLastWord } from "@/lib/accent-text-split";

/** Props of {@link UserPage}. */
export type UserPageProps = {
  /** The blocks of the page, 32px apart. */
  children: ReactNode;
};

/**
 * The wide page after the login (S-08 v1.3, S-09 v2.2 and S-13 v2.3
 * spec.md §2 "Wide user page"): the content is as wide as the header row.
 *
 * @param props - See {@link UserPageProps}.
 * @returns The page element.
 */
export function UserPage({ children }: UserPageProps) {
  // The root layout gives the 1180px width with its padding and 24px
  // (32px from 1024px) above and below; this adds the rest of design.html:
  // 32 / 48 / 56px above the content and 64px below it.
  return (
    <div
      data-slot="user-page"
      className="flex flex-col gap-8 pt-2 pb-10 md:pt-6 lg:pb-8"
    >
      {children}
    </div>
  );
}

/** Props of {@link UserPageTitle}. */
export type UserPageTitleProps = {
  /** The title text from the message files. */
  title: string;
  /** An id lets a script move the focus to the title. */
  id?: string;
};

/**
 * The title of a page after the login: the page `h1` in `text-display`.
 * Its last word is the accent word; a title of one word is the accent word
 * as a whole (S-09 v2.2 spec.md §2 "Title").
 *
 * @param props - See {@link UserPageTitleProps}.
 * @returns The heading element.
 */
export function UserPageTitle({ title, id }: UserPageTitleProps) {
  const { leadText, accentText } = splitTitleAtLastWord(title);
  return (
    <h1
      id={id}
      tabIndex={id === undefined ? undefined : -1}
      className="text-display wrap-break-word text-foreground"
    >
      {accentText !== null && leadText}
      <em className="accent-word">{accentText ?? leadText}</em>
    </h1>
  );
}
