/**
 * Full page loads in the browser (MEMORY D-237). With Cache Components,
 * Next.js keeps visited pages hidden in React Activity with their state;
 * a full page load clears that state and every cached query, so nothing
 * of the old session stays after the session ends.
 */

/**
 * Load the given URL as a new page and replace the current history entry,
 * so "Back" does not open the page of the ended session again.
 *
 * @param url - The path or URL to load, for example `/login`.
 */
export function replaceLocation(url: string): void {
  window.location.replace(url);
}
