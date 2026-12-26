import type { Page, Request } from "@playwright/test";

import type { KnowledgeSource } from "@/features/admin/knowledge-source-types";
import type { MockApiFailure } from "@/tests/e2e/support/mock-admin-authorities";
import { apiBaseUrl } from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";

/** One request the page sent to the mocked endpoints. */
export type MockKnowledgeSourceRequest = {
  method: string;
  /** The path after `/api/v1/admin/knowledge-sources`; empty for the list. */
  path: string;
  /** The query with its question mark, or an empty text. */
  query: string;
  /** The JSON body, or null for a form or no body. */
  body: unknown;
  /** The request itself, for its headers and its raw body. */
  request: Request;
};

/** The methods of the mocked endpoints. */
type MockKnowledgeSourceMethod = "GET" | "POST" | "PATCH" | "DELETE";

/** What a test can do with the mocked knowledge source endpoints. */
export type MockKnowledgeSources = {
  /** Give every request of one method so far, in order. */
  getRequests: (method: string) => MockKnowledgeSourceRequest[];
  /** Answer the next request of this method with an error, or not at all. */
  failNext: (
    method: MockKnowledgeSourceMethod,
    failure: MockApiFailure | "noConnection",
  ) => void;
  /** Answer every later request with this error; null ends that. */
  refuseEveryRequest: (failure: MockApiFailure | null) => void;
  /**
   * Hold the answer of the next request of this method until the returned
   * function runs.
   */
  holdNext: (method: MockKnowledgeSourceMethod) => () => void;
  /** Change a stored source, like the background work does. */
  changeSource: (
    knowledgeSourceId: string,
    changedFields: Partial<KnowledgeSource>,
  ) => void;
  /** Remove every stored source except the first ones. */
  keepOnlyFirst: (sourceCount: number) => void;
};

const defaultPageSize = 20;

/**
 * Build a knowledge source as the admin list gives it.
 *
 * @param number - A number that makes the id and the title different.
 * @param changedFields - Fields that differ from the default.
 * @returns The source: an indexed web page.
 */
export function buildMockKnowledgeSource(
  number: number,
  changedFields: Partial<KnowledgeSource> = {},
): KnowledgeSource {
  return {
    id: `9b1b0000-0000-4000-8000-${String(number).padStart(12, "0")}`,
    authority_id: "9a1b0000-0000-4000-8000-000000000001",
    source_type: "url",
    title: `Quelle ${number}`,
    source_url: `https://www.amt.example/seite-${number}`,
    text_content: null,
    indexing_status: "indexed",
    error_code: null,
    chunk_count: 12,
    page_count: null,
    empty_page_count: null,
    skipped_document_count: null,
    last_indexed_at: "2026-12-18T10:00:00Z",
    next_crawl_at: "2027-01-17T10:00:00Z",
    // Far away: the page compares it with the real clock of the test run.
    searchable_until: "2099-02-16T10:00:00Z",
    created_at: "2026-12-01T09:15:00Z",
    updated_at: "2026-12-18T10:00:00Z",
    ...changedFields,
  };
}

/**
 * Answer the knowledge source endpoints like API_DESIGN §5.3: the list with
 * its filters and pages and without texts, one source with its text, adding
 * a text, URL or PDF source, changing one, replacing a PDF file, reading one
 * again and deleting one. Every change sets the source to `pending` with no
 * chunks; "read again" sets it to `pending` and keeps them.
 *
 * @param page - The Playwright page.
 * @param initialSources - The sources the mock starts with, newest first.
 * @returns The controls of the mock.
 */
export async function mockKnowledgeSources(
  page: Page,
  initialSources: KnowledgeSource[],
): Promise<MockKnowledgeSources> {
  let sources = [...initialSources];
  const requests: MockKnowledgeSourceRequest[] = [];
  const nextFailures = new Map<string, MockApiFailure | "noConnection">();
  let refusal: MockApiFailure | null = null;
  const heldAnswers = new Map<string, Promise<void>>();
  const listPath = "/api/v1/admin/knowledge-sources";

  /** Store a changed source and set it back to the start of the work. */
  function storeChange(
    storedSource: KnowledgeSource,
    changedFields: Partial<KnowledgeSource>,
  ): KnowledgeSource {
    const changedSource: KnowledgeSource = {
      ...storedSource,
      ...changedFields,
      indexing_status: "pending",
      error_code: null,
      chunk_count: 0,
      page_count: null,
      empty_page_count: null,
      skipped_document_count: null,
      searchable_until: null,
    };
    sources = sources.map((source) =>
      source.id === storedSource.id ? changedSource : source,
    );
    return changedSource;
  }

  await page.route(
    (url) =>
      url.origin === new URL(apiBaseUrl).origin &&
      (url.pathname === listPath || url.pathname.startsWith(`${listPath}/`)),
    async (route) => {
      const request = route.request();
      const method = request.method();
      if (method === "OPTIONS") {
        await fulfillJson(route, 204);
        return;
      }

      const url = new URL(request.url());
      const path = url.pathname.slice(listPath.length);
      const isJson = request.headers()["content-type"] === "application/json";
      const body = isJson
        ? (request.postDataJSON() as Partial<KnowledgeSource>)
        : null;
      requests.push({ method, path, query: url.search, body, request });

      const heldAnswer = heldAnswers.get(method);
      heldAnswers.delete(method);
      await heldAnswer;

      const sourceId = path.split("/")[1];
      const storedSource = sources.find((source) => source.id === sourceId);
      const isUnknownSource =
        path !== "" && path !== "/pdf-uploads" && storedSource === undefined;
      const failure =
        refusal ??
        nextFailures.get(method) ??
        (isUnknownSource ? { status: 404, code: "not_found" } : null);
      nextFailures.delete(method);
      if (failure === "noConnection") {
        await route.abort("connectionfailed");
        return;
      }
      if (failure !== null) {
        await fulfillJson(route, failure.status, {
          type: "about:blank",
          title: "Invented E2E error",
          status: failure.status,
          detail: "Invented E2E error detail.",
          code: failure.code,
          ...("errors" in failure ? { errors: failure.errors } : {}),
        });
        return;
      }

      if (storedSource !== undefined) {
        if (method === "GET") {
          await fulfillJson(route, 200, storedSource);
        } else if (method === "DELETE") {
          sources = sources.filter((source) => source.id !== sourceId);
          await fulfillJson(route, 204);
        } else if (path.endsWith("/reindex")) {
          const waitingSource: KnowledgeSource = {
            ...storedSource,
            indexing_status: "pending",
            error_code: null,
          };
          sources = sources.map((source) =>
            source.id === sourceId ? waitingSource : source,
          );
          await fulfillJson(route, 202, waitingSource);
        } else {
          await fulfillJson(route, 202, storeChange(storedSource, body ?? {}));
        }
        return;
      }

      if (method === "POST") {
        const createdSource = buildMockKnowledgeSource(900 + requests.length, {
          title: "PDF-Quelle",
          source_type: "pdf",
          source_url: null,
          ...(body ?? {}),
          indexing_status: "pending",
          chunk_count: 0,
          last_indexed_at: null,
          next_crawl_at: null,
        });
        sources = [createdSource, ...sources];
        await fulfillJson(route, 202, createdSource);
        return;
      }

      const authorityId = url.searchParams.get("authority_id");
      const indexingStatus = url.searchParams.get("indexing_status");
      const askedPage = Number(url.searchParams.get("page") ?? "1");
      const matchingSources = sources.filter(
        (source) =>
          (authorityId === null || source.authority_id === authorityId) &&
          (indexingStatus === null ||
            source.indexing_status === indexingStatus),
      );
      const firstIndex = (askedPage - 1) * defaultPageSize;
      await fulfillJson(route, 200, {
        items: matchingSources
          .slice(firstIndex, firstIndex + defaultPageSize)
          .map((source) => ({ ...source, text_content: null })),
        page: askedPage,
        page_size: defaultPageSize,
        total_items: matchingSources.length,
        total_pages: Math.ceil(matchingSources.length / defaultPageSize),
      });
    },
  );

  return {
    getRequests: (method) =>
      requests.filter((request) => request.method === method),
    failNext: (method, failure) => {
      nextFailures.set(method, failure);
    },
    refuseEveryRequest: (failure) => {
      refusal = failure;
    },
    holdNext: (method) => {
      let releaseAnswer: () => void = () => {};
      heldAnswers.set(
        method,
        new Promise<void>((resolve) => {
          releaseAnswer = resolve;
        }),
      );
      return releaseAnswer;
    },
    changeSource: (knowledgeSourceId, changedFields) => {
      sources = sources.map((source) =>
        source.id === knowledgeSourceId
          ? { ...source, ...changedFields }
          : source,
      );
    },
    keepOnlyFirst: (sourceCount) => {
      sources = sources.slice(0, sourceCount);
    },
  };
}
