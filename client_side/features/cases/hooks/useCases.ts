/**
 * Hooks that read the cases of the user from the API (API_DESIGN §4.4). The
 * cache is emptied on logout and on a user change (MEMORY D-146).
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";

import type { CaseDetail, CaseList } from "@/features/cases/case-types";
import { requestApi } from "@/lib/api";
import { ApiError } from "@/lib/api/client";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/**
 * The start of the query key of every case query. A page that confirms or
 * corrects a letter header, or deletes a letter, invalidates it, because
 * that changes the cases (PRD C-01, H-04).
 */
export const casesQueryKey = ["cases"] as const;

const caseListQueryKey = [...casesQueryKey, "list"] as const;

/**
 * Tell whether an error says that a case does not exist (any more).
 *
 * @param error - The error of a query.
 * @returns True for `404`.
 */
export function isCaseGoneError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

/**
 * Give the query of `GET /api/v1/cases`. It runs only while a user is logged
 * in.
 *
 * @returns The TanStack Query result; its data is the list of the cases.
 */
export function useCaseList() {
  const { status, getAccessToken } = useAuthSession();
  return useQuery({
    queryKey: caseListQueryKey,
    queryFn: async ({ signal }): Promise<CaseList> =>
      requestApi("/api/v1/cases", {
        method: "GET",
        accessToken: await getAccessToken(),
        signal,
      }),
    enabled: status === "authenticated",
  });
}

/**
 * Give the query of `GET /api/v1/cases/{case_id}`. The key holds the id of
 * the case, never its number. A `404` means that the list of the page is
 * old, so the list is read again.
 *
 * @param caseId - The id of the case, or null without a chosen case.
 * @returns The TanStack Query result; its data is the case.
 */
export function useCaseDetail(caseId: string | null) {
  const { status, getAccessToken } = useAuthSession();
  const queryClient = useQueryClient();
  return useQuery({
    queryKey: [...casesQueryKey, "detail", caseId],
    queryFn: async ({ signal }): Promise<CaseDetail> => {
      try {
        return await requestApi("/api/v1/cases/{case_id}", {
          method: "GET",
          accessToken: await getAccessToken(),
          pathParameters: { case_id: caseId ?? "" },
          signal,
        });
      } catch (error) {
        if (isCaseGoneError(error)) {
          void queryClient.invalidateQueries({ queryKey: caseListQueryKey });
        }
        throw error;
      }
    },
    enabled: status === "authenticated" && caseId !== null,
  });
}
