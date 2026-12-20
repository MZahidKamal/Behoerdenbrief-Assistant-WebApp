import type { Page } from "@playwright/test";

import type {
  AdminAuthority,
  AuthorityChangeRequest,
  AuthorityCreateRequest,
} from "@/features/admin/authority-types";
import { apiBaseUrl } from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";

/** An error answer the mock gives instead of the normal answer. */
export type MockApiFailure = {
  /** The HTTP status. */
  status: number;
  /** The API error code, for example `authority_name_exists`. */
  code: string;
  /** The field errors of a `422 validation_failed`. */
  errors?: Array<{ pointer: string; code: string; detail: string }>;
};

/** One request the page sent to the mocked endpoints. */
export type MockAuthorityRequest = {
  method: string;
  path: string;
  body: unknown;
};

/** What a test can do with the mocked admin authorities endpoints. */
export type MockAdminAuthorities = {
  /** Give every request sent so far, in order. */
  getRequests: () => MockAuthorityRequest[];
  /** Answer the next request of this method with an error. */
  failNext: (method: "GET" | "POST" | "PATCH", failure: MockApiFailure) => void;
  /** Answer every later request with this error, whatever the method. */
  refuseEveryRequest: (failure: MockApiFailure) => void;
  /**
   * Hold the answer of the next `GET` until the returned function is
   * called, so a test sees the loading state.
   */
  holdNextList: () => () => void;
};

// The time the mock gives a changed authority.
const changedAtTimeStamp = "2026-12-20T10:00:00Z";

/**
 * Build an authority as the admin list gives it.
 *
 * @param number - A number that makes the id and the name different.
 * @param changedFields - Fields that differ from the default.
 * @returns The authority.
 */
export function buildMockAuthority(
  number: number,
  changedFields: Partial<AdminAuthority> = {},
): AdminAuthority {
  return {
    id: `9a1b0000-0000-4000-8000-${String(number).padStart(12, "0")}`,
    display_name: `Behörde ${number}`,
    description: null,
    alternative_names: [],
    is_active: true,
    knowledge_source_count: 0,
    indexed_knowledge_source_count: 0,
    created_at: "2026-12-01T09:15:00Z",
    updated_at: "2026-12-18T10:00:00Z",
    ...changedFields,
  };
}

/**
 * Answer `GET` and `POST /api/v1/admin/authorities` and
 * `PATCH /api/v1/admin/authorities/{id}` like API_DESIGN §5.2: the list is
 * sorted by name without case, a name that another authority has gives
 * `409 authority_name_exists`, and a change keeps the other fields. The
 * `GET` is also the admin access check of AdminRouteGuard (MEMORY D-293).
 *
 * @param page - The Playwright page.
 * @param initialAuthorities - The authorities the mock starts with.
 * @returns The controls of the mock.
 */
export async function mockAdminAuthorities(
  page: Page,
  initialAuthorities: AdminAuthority[],
): Promise<MockAdminAuthorities> {
  let authorities = [...initialAuthorities];
  let nextAuthorityNumber = 900;
  const requests: MockAuthorityRequest[] = [];
  const nextFailures = new Map<string, MockApiFailure>();
  let refusal: MockApiFailure | null = null;
  let heldListAnswer: Promise<void> | null = null;
  const listUrl = `${apiBaseUrl}/api/v1/admin/authorities`;

  await page.route(
    (url) => url.href === listUrl || url.href.startsWith(`${listUrl}/`),
    async (route) => {
      const request = route.request();
      const method = request.method();
      if (method === "OPTIONS") {
        await fulfillJson(route, 204);
        return;
      }

      const path = new URL(request.url()).pathname;
      const body: unknown = request.postDataJSON();
      requests.push({ method, path, body });

      if (method === "GET" && heldListAnswer !== null) {
        const heldAnswer = heldListAnswer;
        heldListAnswer = null;
        await heldAnswer;
      }

      const failure = refusal ?? nextFailures.get(method) ?? null;
      nextFailures.delete(method);
      if (failure !== null) {
        await fulfillJson(route, failure.status, {
          type: "about:blank",
          title: "Invented E2E error",
          status: failure.status,
          detail: "Invented E2E error detail.",
          code: failure.code,
          ...(failure.errors === undefined ? {} : { errors: failure.errors }),
        });
        return;
      }

      const isNameTakenByAnother = (name: string, ownId: string | null) =>
        authorities.some(
          (authority) =>
            authority.id !== ownId &&
            authority.display_name.toLowerCase() === name.toLowerCase(),
        );
      const nameConflict = {
        type: "about:blank",
        title: "Invented E2E error",
        status: 409,
        detail: "Invented E2E error detail.",
        code: "authority_name_exists",
      };

      if (method === "GET") {
        const sortedAuthorities = [...authorities].sort((first, second) =>
          first.display_name.toLowerCase() < second.display_name.toLowerCase()
            ? -1
            : 1,
        );
        await fulfillJson(route, 200, { items: sortedAuthorities });
        return;
      }

      if (method === "POST") {
        const createRequest = body as AuthorityCreateRequest;
        if (isNameTakenByAnother(createRequest.display_name, null)) {
          await fulfillJson(route, 409, nameConflict);
          return;
        }
        nextAuthorityNumber += 1;
        const createdAuthority = buildMockAuthority(nextAuthorityNumber, {
          display_name: createRequest.display_name,
          description: createRequest.description ?? null,
          alternative_names: createRequest.alternative_names ?? [],
          is_active: createRequest.is_active,
          updated_at: changedAtTimeStamp,
        });
        authorities = [...authorities, createdAuthority];
        await fulfillJson(route, 201, createdAuthority);
        return;
      }

      // PATCH: the id is the last part of the path.
      const authorityId = path.split("/").at(-1) as string;
      const changeRequest = body as AuthorityChangeRequest;
      const storedAuthority = authorities.find(
        (authority) => authority.id === authorityId,
      );
      if (storedAuthority === undefined) {
        await fulfillJson(route, 404, { ...nameConflict, status: 404, code: "not_found" });
        return;
      }
      if (
        changeRequest.display_name !== undefined &&
        changeRequest.display_name !== null &&
        isNameTakenByAnother(changeRequest.display_name, authorityId)
      ) {
        await fulfillJson(route, 409, nameConflict);
        return;
      }
      const changedAuthority: AdminAuthority = {
        ...storedAuthority,
        ...(changeRequest as Partial<AdminAuthority>),
        updated_at: changedAtTimeStamp,
      };
      authorities = authorities.map((authority) =>
        authority.id === authorityId ? changedAuthority : authority,
      );
      await fulfillJson(route, 200, changedAuthority);
    },
  );

  return {
    getRequests: () => requests,
    failNext: (method, failure) => {
      nextFailures.set(method, failure);
    },
    refuseEveryRequest: (failure) => {
      refusal = failure;
    },
    holdNextList: () => {
      let releaseList: () => void = () => {};
      heldListAnswer = new Promise<void>((resolve) => {
        releaseList = resolve;
      });
      return releaseList;
    },
  };
}
