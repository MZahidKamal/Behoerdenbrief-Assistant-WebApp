/**
 * Unit tests for the registration hook. The API client is mocked at the
 * `lib/api/client.ts` level (ARCHITECTURE §9.3); ApiError stays real.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useCreateRegistration } from "@/features/users/hooks/useCreateRegistration";
import type { RegistrationRequest } from "@/features/users/registration-form-schema";
import { ApiError } from "@/lib/api/client";

// The mocked typed request. vi.hoisted makes it exist before the
// vi.mock factory runs.
const fakeApiClient = vi.hoisted(() => ({ requestApi: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

// A valid request body with invented data.
const registrationRequest: RegistrationRequest = {
  email: "rahim@example.com",
  password: "a-long-passphrase-2026",
  first_name: "Rahim",
  last_name: "Uddin",
  date_of_birth: "1990-05-14",
  disclaimer_accepted: true,
  privacy_terms_accepted: true,
};

/**
 * Run the hook inside a new query client.
 *
 * @returns The renderHook result with the mutation.
 */
function renderCreateRegistrationHook() {
  const queryClient = new QueryClient();
  function QueryTestProvider({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
  }
  return renderHook(() => useCreateRegistration(), {
    wrapper: QueryTestProvider,
  });
}

describe("useCreateRegistration", () => {
  beforeEach(() => {
    fakeApiClient.requestApi.mockReset();
    fakeApiClient.requestApi.mockResolvedValue({
      next_step: "enter_verification_code",
    });
  });

  it("test_create_registration_posts_request_body_when_mutation_runs", async () => {
    // Arrange
    const { result } = renderCreateRegistrationHook();

    // Act
    act(() => {
      result.current.mutate(registrationRequest);
    });

    // Assert
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith(
      "/api/v1/registrations",
      { method: "POST", body: registrationRequest },
    );
    expect(result.current.data).toEqual({
      next_step: "enter_verification_code",
    });
  });

  it("test_create_registration_returns_api_error_when_request_fails", async () => {
    // Arrange
    const apiError = new ApiError({
      status: 409,
      code: "possible_existing_account",
      title: "Possible existing account",
      detail: null,
      instance: null,
      fieldErrors: [],
    });
    fakeApiClient.requestApi.mockRejectedValue(apiError);
    const { result } = renderCreateRegistrationHook();

    // Act
    act(() => {
      result.current.mutate(registrationRequest);
    });

    // Assert
    await waitFor(() => {
      expect(result.current.isError).toBe(true);
    });
    expect(result.current.error).toBe(apiError);
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
  });
});
