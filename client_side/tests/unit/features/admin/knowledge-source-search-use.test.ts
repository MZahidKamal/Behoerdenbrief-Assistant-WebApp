/**
 * Unit tests for what a source card says about the search (SCREENS S-18;
 * RAG §6.1).
 */
import { describe, expect, it } from "vitest";

import { getSearchUse } from "@/features/admin/knowledge-source-search-use";
import { indexingStatuses } from "@/features/admin/knowledge-source-types";
import { buildKnowledgeSource } from "@/tests/support/knowledge-source";

const endTimeStamp = "2027-01-01T12:00:00Z";
const endTime = Date.parse(endTimeStamp);

describe("getSearchUse", () => {
  it("test_failed_web_page_is_used_up_to_the_exact_end", () => {
    const failedSource = buildKnowledgeSource({
      indexing_status: "failed",
      searchable_until: endTimeStamp,
    });
    expect(getSearchUse(failedSource, endTime)).toEqual({
      kind: "until",
      endTimeStamp,
    });
    expect(getSearchUse(failedSource, endTime + 1)).toEqual({ kind: "ended" });
  });

  it.each(indexingStatuses)(
    "test_%s_web_page_is_not_used_after_the_end",
    (indexingStatus) => {
      const oldSource = buildKnowledgeSource({
        indexing_status: indexingStatus,
        searchable_until: endTimeStamp,
      });
      expect(getSearchUse(oldSource, endTime + 1)).toEqual({ kind: "ended" });
    },
  );

  it.each(["pending", "processing", "indexed"] as const)(
    "test_%s_web_page_before_the_end_has_no_line",
    (indexingStatus) => {
      const source = buildKnowledgeSource({
        indexing_status: indexingStatus,
        searchable_until: endTimeStamp,
      });
      expect(getSearchUse(source, endTime)).toBeNull();
    },
  );

  it.each(["url", "text", "pdf"] as const)(
    "test_%s_source_without_chunks_has_a_line_only_after_a_failure",
    (sourceType) => {
      const emptySource = buildKnowledgeSource({
        source_type: sourceType,
        chunk_count: 0,
        searchable_until: null,
      });
      expect(
        getSearchUse({ ...emptySource, indexing_status: "failed" }, endTime),
      ).toEqual({ kind: "nothing" });
      expect(
        getSearchUse({ ...emptySource, indexing_status: "pending" }, endTime),
      ).toBeNull();
    },
  );

  it("test_failed_source_with_chunks_and_without_an_end_has_no_line", () => {
    const source = buildKnowledgeSource({
      source_type: "text",
      indexing_status: "failed",
      searchable_until: null,
    });
    expect(getSearchUse(source, endTime)).toBeNull();
  });
});
