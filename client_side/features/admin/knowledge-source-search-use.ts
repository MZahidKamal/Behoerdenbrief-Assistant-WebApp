/**
 * What the search still uses from a knowledge source (SCREENS S-18; RAG
 * §6.1). The server calculates the end of the time; this file only compares
 * it with the clock, so the rule itself stays in one place.
 */
import type { KnowledgeSource } from "@/features/admin/knowledge-source-types";

/** What a card says about the search. */
export type SearchUse =
  /** The last reading failed; the old content is used until this time. */
  | { kind: "until"; endTimeStamp: string }
  /** The content is too old; the search does not use it any more. */
  | { kind: "ended" }
  /** Nothing of the source was ever saved, or it is deleted. */
  | { kind: "nothing" };

/**
 * Tell what the card of a source says about the search.
 *
 * @param source - The source from the list.
 * @param currentTime - The browser clock in milliseconds.
 * @returns The line to show, or null for a source without a problem.
 */
export function getSearchUse(
  source: KnowledgeSource,
  currentTime: number,
): SearchUse | null {
  const hasFailed = source.indexing_status === "failed";
  if (source.chunk_count === 0) {
    return hasFailed ? { kind: "nothing" } : null;
  }
  // Without an end, the source is no web page, or the server does not know it.
  if (source.searchable_until === null) {
    return null;
  }
  // Exactly at the end, the search still uses the source.
  if (currentTime > Date.parse(source.searchable_until)) {
    return { kind: "ended" };
  }
  return hasFailed
    ? { kind: "until", endTimeStamp: source.searchable_until }
    : null;
}
