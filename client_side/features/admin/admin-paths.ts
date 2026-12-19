/**
 * Paths of the admin area and the links of its navigation (SCREENS S-16,
 * UI_DESIGN §7.3, MEMORY D-293).
 */

/** The first page of the admin area; `/admin` redirects here. */
export const adminAuthoritiesPath = "/admin/authorities";

/** One link of the admin navigation. */
export type AdminNavigationItem = {
  /** The path the link opens. */
  path: string;
  /** The key of the link text in the `adminNavigation` messages. */
  messageKey: "authoritiesLink";
};

/**
 * The links of the admin navigation, in their order. Each later admin task
 * adds its own page here, so no link points to a page that is not built.
 */
export const adminNavigationItems: readonly AdminNavigationItem[] = [
  { path: adminAuthoritiesPath, messageKey: "authoritiesLink" },
];
