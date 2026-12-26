import type {
  LetterListItem,
  LetterListPage,
} from "@/features/letters/letter-history";

const defaultPageSize = 20;

/**
 * Build a letter as the history gives it.
 *
 * @param number - A number that makes the id and the letter number different.
 * @param changedFields - Fields that differ from the default.
 * @returns The letter: just uploaded, so nothing is known about it.
 */
export function buildLetterListItem(
  number: number,
  changedFields: Partial<LetterListItem> = {},
): LetterListItem {
  const sixDigits = String(number).padStart(6, "0");
  return {
    id: `7c1b0000-0000-4000-8000-000000${sixDigits}`,
    authority: null,
    transaction_number: `V-2026-${sixDigits}`,
    processing_status: "queued",
    effective_deadline: null,
    reply_needed: null,
    latest_version_number: null,
    is_sent: false,
    created_at: "2026-12-20T10:00:00Z",
    ...changedFields,
  };
}

/**
 * Build one page of the history like API_DESIGN §1.6: a page after the last
 * one is empty.
 *
 * @param letters - All letters, newest first.
 * @param page - The page number, starting at 1.
 * @returns The page with at most 20 letters.
 */
export function buildLetterListPage(
  letters: readonly LetterListItem[],
  page: number,
): LetterListPage {
  const firstIndex = (page - 1) * defaultPageSize;
  return {
    items: letters.slice(firstIndex, firstIndex + defaultPageSize),
    page,
    page_size: defaultPageSize,
    total_items: letters.length,
    total_pages: Math.ceil(letters.length / defaultPageSize),
  };
}
