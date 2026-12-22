import type { ReactNode } from "react";

import { UserPageTitle } from "@/components/ui/UserPage";
import { getNameInitials } from "@/lib/name-initials";

/** Props of {@link PageHead}. */
export type PageHeadProps = {
  /** The first name of the user, for the initials. */
  firstName: string;
  /** The last name of the user, for the initials. */
  lastName: string;
  /** The page title from the message files. */
  title: string;
  /** The lines under the title. */
  children: ReactNode;
};

/**
 * The head of a page about the user (S-08 v1.3 and S-13 v2.3 spec.md §2):
 * a round avatar with the initials, and beside it the page title with its
 * lines. On a narrow screen the text goes under the avatar.
 *
 * @param props - See {@link PageHeadProps}.
 * @returns The page head element.
 */
export function PageHead({
  firstName,
  lastName,
  title,
  children,
}: PageHeadProps) {
  return (
    <div
      data-slot="page-head"
      className="flex flex-wrap items-center gap-5 md:gap-6"
    >
      {/* Decoration only: the name is in the text beside it or below. */}
      <span
        aria-hidden="true"
        data-slot="initials-avatar"
        className="initials-avatar"
      >
        {getNameInitials(firstName, lastName)}
      </span>
      {/* min-w-0: a long name wraps and never widens the page. */}
      <div className="flex min-w-0 flex-[1_1_280px] flex-col gap-1">
        <UserPageTitle title={title} />
        {children}
      </div>
    </div>
  );
}
