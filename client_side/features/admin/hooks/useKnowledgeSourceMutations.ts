/**
 * Hooks that add a knowledge source, change it and replace its PDF file
 * (SCREENS S-18; PRD AD-02, AD-05; API_DESIGN §5.3). Each save is exactly
 * one request. It ends after the source list is loaded again, so the page
 * shows the new state when the form closes.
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
import { useAuthSession } from "@/lib/AuthSessionProvider";

/** Sends one save; it gets the access token of the admin. */
type SaveRequest<Variables> = (
  variables: Variables,
  accessToken: string | undefined,
) => Promise<KnowledgeSource>;

/**
 * Give a mutation for one kind of save, with everything that all saves have
 * in common: the token, the reload of the lists, and the 403 and 404.
 *
 * @param sendRequest - Sends the request.
 * @returns The TanStack Query mutation. Its `error` is an ApiError when the
 *   API refused the save.
 */
function useKnowledgeSourceSave<Variables>(
  sendRequest: SaveRequest<Variables>,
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
