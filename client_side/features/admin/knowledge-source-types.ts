/**
 * The generated types of the knowledge sources in the admin area
 * (API_DESIGN §5.3), with short names for the feature, and the values of
 * the status filter.
 */
import type { components } from "@/lib/api/schema";

/** One knowledge source in the admin view. */
export type KnowledgeSource = components["schemas"]["KnowledgeSourceResponse"];

/** One page of the source list. */
export type KnowledgeSourcePage =
  components["schemas"]["PaginatedResponse_KnowledgeSourceResponse_"];

/** Where the text of a source comes from. */
export type KnowledgeSourceType = components["schemas"]["KnowledgeSourceType"];

/** The state of the background work on a source. */
export type IndexingStatus = components["schemas"]["IndexingStatus"];

/** The body that adds a text or URL source. */
export type KnowledgeSourceCreateRequest =
  components["schemas"]["KnowledgeSourceCreateRequest"];

/** The body that changes a source. */
export type KnowledgeSourceChangeRequest =
  components["schemas"]["KnowledgeSourceUpdateRequest"];

/** Every status, in the order of the work; also the order of the filter. */
export const indexingStatuses = [
  "pending",
  "processing",
  "indexed",
  "failed",
] as const satisfies readonly IndexingStatus[];

/** Every type, in the order of the form. */
export const knowledgeSourceTypes = [
  "url",
  "text",
  "pdf",
] as const satisfies readonly KnowledgeSourceType[];
