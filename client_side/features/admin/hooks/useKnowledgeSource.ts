/**
 * Hook that reads one knowledge source with
 * `GET /api/v1/admin/knowledge-sources/{knowledge_source_id}` (API_DESIGN
 * §5.3). Only this answer has the text of a text source, so the edit form
 * needs it.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { reactToKnowledgeSourceError } from "@/features/admin/knowledge-source-list-refresh";
import type { KnowledgeSource } from "@/features/admin/knowledge-source-types";
import { requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/**
 * Give one knowledge source for an edit form. It is loaded once when the
 * form opens and never again while the form is open, so the typed values are
 * always compared with the values the form started with. Nothing stays in
 * the cache after the form closed.
 *
 * @param knowledgeSourceId - The id of the source.
 * @param isNeeded - False when the form can use the source of the list.
 * @returns The TanStack Query result.
 */
export function useKnowledgeSource(
  knowledgeSourceId: string,
  isNeeded: boolean,
) {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  return useQuery({
    queryKey: ["admin", "knowledge-sources", "one", knowledgeSourceId],
    queryFn: async ({ signal }): Promise<KnowledgeSource> => {
      try {
        return await requestApi(
          "/api/v1/admin/knowledge-sources/{knowledge_source_id}",
          {
            method: "GET",
            accessToken: await getAccessToken(),
            pathParameters: { knowledge_source_id: knowledgeSourceId },
            signal,
          },
        );
      } catch (error) {
        reactToKnowledgeSourceError(queryClient, getAccessToken, error);
        throw error;
      }
    },
    enabled: isNeeded,
    staleTime: Infinity,
    gcTime: 0,
  });
}
