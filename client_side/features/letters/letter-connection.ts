/**
 * The requests of a new letter (API_DESIGN §4.5): send the files and look
 * whether they arrived. They run through the caches of TanStack Query, because
 * ExpiredSessionHandler watches these for an ended session (MEMORY D-234).
 * Nothing stays in the caches.
 */
import type { QueryClient } from "@tanstack/react-query";

import { subscriptionOverviewQueryKey } from "@/features/billing/hooks/useSubscriptionOverview";
import { letterHistoryQueryKey } from "@/features/letters/letter-history";
import type { LetterConnection } from "@/features/letters/letter-upload-store";
import { ApiError, networkErrorCode, requestApi, uploadToApi } from "@/lib/api";

const lettersPath = "/api/v1/letters";

// A look for the letter that takes longer counts as failed.
const readTimeLimitMilliseconds = 15_000;

/**
 * Build the connection that the upload store needs.
 *
 * @param queryClient - The query client of the app.
 * @param getAccessToken - Reads the token at the moment of each request.
 * @returns The requests.
 */
export function createLetterConnection(
  queryClient: QueryClient,
  getAccessToken: () => Promise<string | undefined>,
): LetterConnection {
  return {
    findUploadedLetter: (uploadKey) =>
      queryClient.fetchQuery({
        queryKey: ["letters", "uploaded", uploadKey],
        queryFn: async () => {
          const timeLimit = AbortSignal.timeout(readTimeLimitMilliseconds);
          try {
            // One key has at most one letter (API_DESIGN §4.5).
            const { items } = await requestApi(lettersPath, {
              method: "GET",
              queryParameters: {
                page: 1,
                page_size: 1,
                upload_key: uploadKey,
              },
              accessToken: await getAccessToken(),
              signal: timeLimit,
            });
            return items.at(0) ?? null;
          } catch (error) {
            if (!timeLimit.aborted) {
              throw error;
            }
            throw new ApiError({
              status: 0,
              code: networkErrorCode,
              title: "The look for the letter took too long.",
              detail: null,
              instance: null,
              fieldErrors: [],
            });
          }
        },
        // Always a new answer, one try, also when the browser says that it
        // is offline: then it fails at once and does not wait.
        staleTime: 0,
        gcTime: 0,
        retry: false,
        networkMode: "always",
      }),

    uploadFiles: (files, uploadKey, { signal, onProgress, onBodySent }) =>
      queryClient
        .getMutationCache()
        .build(queryClient, {
          mutationFn: async () =>
            uploadToApi(lettersPath, {
              multipartBody: { pages: files },
              idempotencyKey: uploadKey,
              accessToken: await getAccessToken(),
              signal,
              onProgress,
              onBodySent,
            }),
          // Never sent twice by itself, and forgotten when it is done.
          retry: false,
          gcTime: 0,
          networkMode: "always",
        })
        .execute(undefined),

    onArrived: () => {
      // The letter counts for the limit of this month (PRD B-07).
      void queryClient.invalidateQueries({
        queryKey: subscriptionOverviewQueryKey,
      });
      // The new letter is the first one of the history.
      void queryClient.invalidateQueries({ queryKey: letterHistoryQueryKey });
    },
  };
}
