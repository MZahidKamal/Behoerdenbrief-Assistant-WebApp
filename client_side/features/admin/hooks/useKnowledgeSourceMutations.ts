/**
 * Hooks that add a knowledge source, change it, replace its PDF file, read it
 * again and delete it (SCREENS S-18; PRD AD-02, AD-05; API_DESIGN §5.3). Each
 * of them is exactly one request. It ends after the source list is loaded
 * again, so the page shows the new state when the form or dialog closes.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";

import type { NewKnowledgeSource } from "@/features/admin/knowledge-source-form-schema";
import {
  reactToKnowledgeSourceError,
  refreshKnowledgeSourceLists,
} from "@/features/admin/knowledge-source-list-refresh";
import type {
  KnowledgeSource,
  KnowledgeSourceChangeRequest,
} from "@/features/admin/knowledge-source-types";
import { requestApi } from "@/lib/api";
import { ApiError } from "@/lib/api/client";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/** Sends one save; it gets the access token of the admin. */
type SaveRequest<Variables, Result> = (
  variables: Variables,
  accessToken: string | undefined,
) => Promise<Result>;

/**
 * Give a mutation for one kind of save, with everything that all saves have
 * in common: the token, the reload of the lists, and the 403 and 404.
 *
 * @param sendRequest - Sends the request.
 * @returns The TanStack Query mutation. Its `error` is an ApiError when the
 *   API refused the save.
 */
function useKnowledgeSourceSave<Variables, Result = KnowledgeSource>(
  sendRequest: SaveRequest<Variables, Result>,
) {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  return useMutation({
    mutationFn: async (variables: Variables) =>
      sendRequest(variables, await getAccessToken()),
    onSuccess: () => refreshKnowledgeSourceLists(queryClient, getAccessToken),
    onError: (error) => {
      reactToKnowledgeSourceError(queryClient, getAccessToken, error);
    },
  });
}

/** Send a new source: a PDF as a form, the other types as JSON. */
function sendNewKnowledgeSource(
  newSource: NewKnowledgeSource,
  accessToken: string | undefined,
): Promise<KnowledgeSource> {
  const { authorityId, title } = newSource;
  if (newSource.sourceType === "pdf") {
    return requestApi("/api/v1/admin/knowledge-sources/pdf-uploads", {
      method: "POST",
      accessToken,
      multipartBody: {
        authority_id: authorityId,
        title,
        file: newSource.file,
      },
    });
  }
  return requestApi("/api/v1/admin/knowledge-sources", {
    method: "POST",
    accessToken,
    body: {
      authority_id: authorityId,
      source_type: newSource.sourceType,
      title,
      ...(newSource.sourceType === "url"
        ? { source_url: newSource.sourceUrl }
        : { text_content: newSource.textContent }),
    },
  });
}

/** Give a mutation that adds a source of any type. */
export function useCreateKnowledgeSource() {
  return useKnowledgeSourceSave(sendNewKnowledgeSource);
}

/** What one change of a source needs. */
export type KnowledgeSourceChange = {
  /** The id of the source to change. */
  knowledgeSourceId: string;
  /** Only the fields to change. */
  changes: KnowledgeSourceChangeRequest;
};

/** Give a mutation that changes the title, the text or the address. */
export function useChangeKnowledgeSource() {
  return useKnowledgeSourceSave<KnowledgeSourceChange>(
    ({ knowledgeSourceId, changes }, accessToken) =>
      requestApi("/api/v1/admin/knowledge-sources/{knowledge_source_id}", {
        method: "PATCH",
        accessToken,
        pathParameters: { knowledge_source_id: knowledgeSourceId },
        body: changes,
      }),
  );
}

/** What one new file of a source needs. */
export type KnowledgeSourceFileReplacement = {
  /** The id of the PDF source. */
  knowledgeSourceId: string;
  /** The new PDF. */
  file: File;
};

/** Give a mutation that replaces the file of a PDF source. */
export function useReplaceKnowledgeSourceFile() {
  return useKnowledgeSourceSave<KnowledgeSourceFileReplacement>(
    ({ knowledgeSourceId, file }, accessToken) =>
      requestApi(
        "/api/v1/admin/knowledge-sources/{knowledge_source_id}/pdf-file",
        {
          method: "POST",
          accessToken,
          pathParameters: { knowledge_source_id: knowledgeSourceId },
          multipartBody: { file },
        },
      ),
  );
}

/**
 * How an action on one source ended. `gone` means that somebody deleted the
 * source before: the lists are loaded again, and it is no error.
 */
export type KnowledgeSourceActionEnd = "done" | "gone";

/** Wait for a request about one source; a 404 is an end, not an error. */
async function waitForActionEnd(
  request: Promise<unknown>,
): Promise<KnowledgeSourceActionEnd> {
  try {
    await request;
    return "done";
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      return "gone";
    }
    throw error;
  }
}

/** Give a mutation that starts the reading of a source again, by its id. */
export function useReindexKnowledgeSource() {
  return useKnowledgeSourceSave<string, KnowledgeSourceActionEnd>(
    (knowledgeSourceId, accessToken) =>
      waitForActionEnd(
        requestApi(
          "/api/v1/admin/knowledge-sources/{knowledge_source_id}/reindex",
          {
            method: "POST",
            accessToken,
            pathParameters: { knowledge_source_id: knowledgeSourceId },
          },
        ),
      ),
  );
}

/** Give a mutation that deletes a source with all its knowledge, by its id. */
export function useDeleteKnowledgeSource() {
  return useKnowledgeSourceSave<string, KnowledgeSourceActionEnd>(
    (knowledgeSourceId, accessToken) =>
      waitForActionEnd(
        requestApi("/api/v1/admin/knowledge-sources/{knowledge_source_id}", {
          method: "DELETE",
          accessToken,
          pathParameters: { knowledge_source_id: knowledgeSourceId },
        }),
      ),
  );
}
