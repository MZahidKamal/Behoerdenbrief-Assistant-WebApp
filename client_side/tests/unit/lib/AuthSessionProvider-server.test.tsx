// @vitest-environment node
/**
 * Unit test for AuthSessionProvider during a server render.
 * The first line runs this file in Node.js instead of jsdom, like a
 * server render of a Client Component. The provider must show the
 * "loading" state and must never call the Supabase auth client, because
 * effects do not run on the server (MEMORY D-145, D-146).
 */
import { QueryClientProvider } from "@tanstack/react-query";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import {
  AuthSessionProvider,
  useAuthSession,
} from "@/lib/AuthSessionProvider";
import { createQueryClient } from "@/lib/query-client";

// The mock throws like the real function on the server, so a call during
// render also breaks the render, not only the assertion.
const { getSupabaseAuthClientMock } = vi.hoisted(() => ({
  getSupabaseAuthClientMock: vi.fn(() => {
    throw new Error("The Supabase auth client works only in the browser.");
  }),
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: getSupabaseAuthClientMock,
}));

// Shows the status and the user id, so the test can read them in the HTML.
function AuthSessionStatusProbe() {
  const { status, user } = useAuthSession();
  return <p>{`status=${status}; user=${user?.id ?? "none"}`}</p>;
}

describe("AuthSessionProvider on the server", () => {
  it("test_render_auth_session_provider_shows_loading_and_calls_no_auth_client_when_rendered_on_server", () => {
    // Act
    const renderedHtml = renderToString(
      <QueryClientProvider client={createQueryClient()}>
        <AuthSessionProvider>
          <AuthSessionStatusProbe />
        </AuthSessionProvider>
      </QueryClientProvider>,
    );

    // Assert
    expect(renderedHtml).toContain("status=loading; user=none");
    expect(getSupabaseAuthClientMock).not.toHaveBeenCalled();
  });
});
