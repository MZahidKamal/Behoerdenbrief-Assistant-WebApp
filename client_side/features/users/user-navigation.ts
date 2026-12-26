/**
 * The items of the user area navigation (SCREENS §2.1, UI_DESIGN §7.2,
 * TASKS T-458).
 */
import {
  CreditCard,
  FilePlus,
  House,
  type LucideIcon,
  Mails,
  ShieldUser,
  UserRound,
} from "lucide-react";

import { adminAuthoritiesPath } from "@/features/admin/admin-paths";
import { subscriptionPath } from "@/features/billing/subscription-types";
import {
  letterHistoryPath,
  newLetterPath,
} from "@/features/letters/letter-paths";
import {
  completeProfilePath,
  dashboardPath,
} from "@/features/users/login-redirect";

/** The profile page (SCREENS S-13). */
export const profilePath = "/profile";

/** One item of the user area navigation. */
export type UserNavigationItem = {
  /** The path the link opens. */
  path: string;
  /** The key of the link text in the `userNavigation` messages. */
  messageKey:
    | "homeLink"
    | "lettersLink"
    | "newLetterLink"
    | "subscriptionLink"
    | "profileLink"
    | "adminLink";
  /** The decorative icon of the link. */
  icon: LucideIcon;
  /** True when only an account with the role `admin` sees the item. */
  isOnlyForAdmins?: boolean;
};

/**
 * The items of the navigation, in their order. Each later task adds its own
 * page here, so no link points to a page that is not built. The admin item
 * opens the first page of the admin area.
 */
export const userNavigationItems: readonly UserNavigationItem[] = [
  { path: dashboardPath, messageKey: "homeLink", icon: House },
  { path: letterHistoryPath, messageKey: "lettersLink", icon: Mails },
  { path: newLetterPath, messageKey: "newLetterLink", icon: FilePlus },
  { path: subscriptionPath, messageKey: "subscriptionLink", icon: CreditCard },
  { path: profilePath, messageKey: "profileLink", icon: UserRound },
  {
    path: adminAuthoritiesPath,
    messageKey: "adminLink",
    icon: ShieldUser,
    isOnlyForAdmins: true,
  },
];

/**
 * The user pages without the navigation: before the profile is complete,
 * the route guard leads every other link back to this page.
 */
export const pathsWithoutUserNavigation: readonly string[] = [
  completeProfilePath,
];

/**
 * Tell whether an item leads to the open page or to a page above it, for
 * example "/letters" while "/letters/123" is open.
 *
 * @param itemPath - The path of the item.
 * @param pathname - The path of the open page.
 * @returns True when the item is marked as open.
 */
export function isUserNavigationItemOpen(
  itemPath: string,
  pathname: string,
): boolean {
  return pathname === itemPath || pathname.startsWith(`${itemPath}/`);
}
