/**
 * The types, the query key and the page number of the letter history
 * (SCREENS S-11, API_DESIGN §1.6, §4.5).
 */
import type { components } from "@/lib/api/schema";
import { letterHistoryPath } from "@/features/letters/letter-paths";

/** One letter of the history. */
export type LetterListItem = components["schemas"]["LetterListItemResponse"];

/** One page of the history, newest letter first. */
export type LetterListPage =
  components["schemas"]["PaginatedResponse_LetterListItemResponse_"];

/** The start of the query key of every page of the history. */
export const letterHistoryQueryKey = ["letters", "history"] as const;

// A whole number from 1 without a sign, a point or zeros in front. Six
// digits are more pages than an account can have.
const pageNumberPattern = /^[1-9]\d{0,5}$/;

/**
 * Read the page number of the address.
 *
 * @param pageText - The value of `page` in the address, or null.
 * @returns The page number; 1 for a missing or wrong value.
 */
export function readLetterHistoryPage(pageText: string | null): number {
  return pageText !== null && pageNumberPattern.test(pageText)
    ? Number(pageText)
    : 1;
}

/**
 * Give the address of a page of the history.
 *
 * @param page - The page number, starting at 1.
 * @returns The path; page 1 has no number.
 */
export function getLetterHistoryAddress(page: number): string {
  return page === 1 ? letterHistoryPath : `${letterHistoryPath}?page=${page}`;
}
