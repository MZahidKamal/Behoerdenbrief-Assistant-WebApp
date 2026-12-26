/**
 * Shared test builders for a knowledge source and a page of the source list
 * (API_DESIGN §5.3).
 */
import type {
  KnowledgeSource,
  KnowledgeSourcePage,
} from "@/features/admin/knowledge-source-types";

/**
 * Build a knowledge source as `GET /api/v1/admin/knowledge-sources` gives it.
 *
 * @param changedFields - Fields that differ from the default source.
 * @returns The source: an indexed web page of the first authority.
 */
export function buildKnowledgeSource(
  changedFields: Partial<KnowledgeSource> = {},
): KnowledgeSource {
  return {
    id: "9b1b0000-0000-4000-8000-000000000001",
    authority_id: "9a1b0000-0000-4000-8000-000000000001",
    source_type: "url",
    title: "Beitragssätze 2026",
    source_url: "https://www.krankenkasse.example/beitrag",
    text_content: null,
    indexing_status: "indexed",
    error_code: null,
    chunk_count: 12,
    page_count: null,
    empty_page_count: null,
    skipped_document_count: 0,
    last_indexed_at: "2026-12-18T22:30:00Z",
    next_crawl_at: "2027-01-17T22:30:00Z",
    // Far away: the page compares it with the real clock of the test run.
    searchable_until: "2099-02-16T22:30:00Z",
    created_at: "2026-12-01T09:15:00Z",
    updated_at: "2026-12-18T23:30:00Z",
    ...changedFields,
  };
}

/** The number of sources on one page of the list. */
export const sourcesPerPage = 20;

/**
 * Build one page of the source list, as the API cuts it.
 *
 * @param sources - All sources that match the filters.
 * @param page - The asked page.
 * @returns The answer of the API.
 */
export function buildKnowledgeSourcePage(
  sources: readonly KnowledgeSource[],
  page = 1,
): KnowledgeSourcePage {
  const firstIndex = (page - 1) * sourcesPerPage;
  return {
    items: sources.slice(firstIndex, firstIndex + sourcesPerPage),
    page,
    page_size: sourcesPerPage,
    total_items: sources.length,
    total_pages: Math.ceil(sources.length / sourcesPerPage),
  };
}
