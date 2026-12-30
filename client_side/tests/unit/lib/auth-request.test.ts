/**
 * Unit tests for lib/auth-request.ts (T-467, SECURITY §4.2): the time limit of
 * each request to Supabase Auth, and which answers refuse a refresh.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  authRequestLimitInMilliseconds,
  getRefreshActivityCount,
  requestSupabaseAuth,
} from "@/lib/auth-request";

const authUrl = "https://auth.example.test/auth/v1";
const refreshUrl = `${authUrl}/token?grant_type=refresh_token`;
const passwordUrl = `${authUrl}/token?grant_type=password`;

const fetchMock = vi.fn<typeof fetch>();

/** Reject like a browser when the signal of the request is aborted. */
function rejectOnAbort(signal: AbortSignal | null | undefined): Promise<never> {
  return new Promise((_resolve, reject) => {
    signal?.addEventListener("abort", () => {
      reject(new DOMException("The request was aborted.", "AbortError"));
    });
  });
}

/** Answer with the headers at once and with a body that never ends. */
function answerWithEndlessBody(init: RequestInit | undefined): Response {
  const body = new ReadableStream({
    start(controller) {
      controller.enqueue(new TextEncoder().encode("{"));
      init?.signal?.addEventListener("abort", () => {
        controller.error(new DOMException("Aborted.", "AbortError"));
      });
    },
  });
  return new Response(body, { status: 200 });
}

/** Keep the end of a request, so a test can read it at any time. */
function watchEnd(request: Promise<Response>): () => string {
  let end = "running";
  request.then(
    () => (end = "answered"),
    () => (end = "failed"),
  );
  return () => end;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  fetchMock.mockReset();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("the time limit", () => {
  it("is ten seconds", () => {
    expect(authRequestLimitInMilliseconds).toBe(10_000);
  });

  it("ends a request whose headers never come", async () => {
    fetchMock.mockImplementation((_input, init) => rejectOnAbort(init?.signal));
    const readEnd = watchEnd(requestSupabaseAuth(passwordUrl));

    await vi.advanceTimersByTimeAsync(9_999);
    expect(readEnd()).toBe("running");
    await vi.advanceTimersByTimeAsync(1);

    expect(readEnd()).toBe("failed");
    expect(vi.getTimerCount()).toBe(0);
  });

  it("ends a request whose body never ends", async () => {
    fetchMock.mockImplementation(async (_input, init) =>
      answerWithEndlessBody(init),
    );
    const readEnd = watchEnd(requestSupabaseAuth(passwordUrl));

    await vi.advanceTimersByTimeAsync(9_999);
    expect(readEnd()).toBe("running");
    await vi.advanceTimersByTimeAsync(1);

    expect(readEnd()).toBe("failed");
    expect(vi.getTimerCount()).toBe(0);
  });

  it("gives an answer in time unchanged and leaves no timer", async () => {
    fetchMock.mockResolvedValue(
      new Response('{"name":"আমিনা"}', {
        status: 422,
        statusText: "Unprocessable",
        headers: { "x-supabase-api-version": "2024-01-01" },
      }),
    );

    const response = await requestSupabaseAuth(passwordUrl);

    expect(response.status).toBe(422);
    expect(response.statusText).toBe("Unprocessable");
    expect(response.ok).toBe(false);
    expect(response.headers.get("x-supabase-api-version")).toBe("2024-01-01");
    expect(await response.json()).toEqual({ name: "আমিনা" });
    expect(vi.getTimerCount()).toBe(0);
  });

  it("gives an answer without a body", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    const response = await requestSupabaseAuth(`${authUrl}/logout`);

    expect(response.status).toBe(204);
    expect(await response.text()).toBe("");
  });

  it("leaves no timer after a network error", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(requestSupabaseAuth(passwordUrl)).rejects.toThrow(
      "Failed to fetch",
    );

    expect(vi.getTimerCount()).toBe(0);
  });

  it("passes the method, the headers and the body on", async () => {
    fetchMock.mockResolvedValue(new Response("{}"));

    await requestSupabaseAuth(passwordUrl, {
      method: "POST",
      headers: { apikey: "invented-key" },
      body: "{}",
    });

    expect(fetchMock).toHaveBeenCalledExactlyOnceWith(
      passwordUrl,
      expect.objectContaining({
        method: "POST",
        headers: { apikey: "invented-key" },
        body: "{}",
      }),
    );
  });
});

describe("the signal of the caller", () => {
  it("ends the request before the limit", async () => {
    fetchMock.mockImplementation((_input, init) => rejectOnAbort(init?.signal));
    const caller = new AbortController();
    const readEnd = watchEnd(
      requestSupabaseAuth(passwordUrl, { signal: caller.signal }),
    );
    await vi.advanceTimersByTimeAsync(1_000);
    expect(readEnd()).toBe("running");

    caller.abort();
    await vi.advanceTimersByTimeAsync(0);

    expect(readEnd()).toBe("failed");
    expect(vi.getTimerCount()).toBe(0);
  });

  it("counts when it was aborted before the request", async () => {
    fetchMock.mockImplementation(async (_input, init) => {
      init?.signal?.throwIfAborted();
      return new Response("{}");
    });
    const caller = new AbortController();
    caller.abort();

    const readEnd = watchEnd(
      requestSupabaseAuth(passwordUrl, { signal: caller.signal }),
    );
    await vi.advanceTimersByTimeAsync(0);

    expect(readEnd()).toBe("failed");
  });

  it("does not switch the limit off", async () => {
    fetchMock.mockImplementation((_input, init) => rejectOnAbort(init?.signal));
    const readEnd = watchEnd(
      requestSupabaseAuth(passwordUrl, {
        signal: new AbortController().signal,
      }),
    );

    await vi.advanceTimersByTimeAsync(10_000);

    expect(readEnd()).toBe("failed");
  });

  it("keeps no listener after the answer", async () => {
    fetchMock.mockResolvedValue(new Response("{}"));
    const { signal } = new AbortController();
    const addListener = vi.spyOn(signal, "addEventListener");
    const removeListener = vi.spyOn(signal, "removeEventListener");

    await requestSupabaseAuth(passwordUrl, { signal });

    expect(addListener).toHaveBeenCalledTimes(1);
    expect(removeListener).toHaveBeenCalledExactlyOnceWith(
      "abort",
      addListener.mock.calls[0][1],
    );
  });
});

describe("an answer to a refresh", () => {
  it.each([408, 425, 429])("is no refusal with status %i", async (status) => {
    fetchMock.mockResolvedValue(
      new Response('{"code":"over_request_rate_limit"}', { status }),
    );

    await expect(requestSupabaseAuth(refreshUrl)).rejects.toThrow(
      "Supabase Auth could not refresh the session now.",
    );
  });

  it.each(["<html>Forbidden</html>", "", "null", '"text"', "[]"])(
    "is no refusal with the body %j",
    async (body) => {
      fetchMock.mockResolvedValue(new Response(body, { status: 403 }));

      await expect(requestSupabaseAuth(refreshUrl)).rejects.toThrow(
        "Supabase Auth could not refresh the session now.",
      );
    },
  );

  it("is a refusal with a 400 from Supabase Auth", async () => {
    fetchMock.mockResolvedValue(
      new Response('{"code":"refresh_token_already_used"}', { status: 400 }),
    );

    const response = await requestSupabaseAuth(refreshUrl);

    expect(response.status).toBe(400);
    expect(await response.json()).toEqual({
      code: "refresh_token_already_used",
    });
  });

  it("is told apart from the answer to a login", async () => {
    fetchMock.mockResolvedValue(new Response("{}", { status: 429 }));

    const response = await requestSupabaseAuth(passwordUrl);

    expect(response.status).toBe(429);
  });
});

describe("the count of the refresh activity", () => {
  it("changes at the start and at the end of a refresh", async () => {
    let sendAnswer: (response: Response) => void = () => undefined;
    fetchMock.mockReturnValue(
      new Promise((resolve) => {
        sendAnswer = resolve;
      }),
    );
    const countBefore = getRefreshActivityCount();

    const request = requestSupabaseAuth(refreshUrl);
    expect(getRefreshActivityCount()).toBe(countBefore + 1);
    sendAnswer(new Response("{}"));
    await request;

    expect(getRefreshActivityCount()).toBe(countBefore + 2);
  });

  it("changes at the end of a failed refresh too", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    const countBefore = getRefreshActivityCount();

    await expect(requestSupabaseAuth(refreshUrl)).rejects.toThrow();

    expect(getRefreshActivityCount()).toBe(countBefore + 2);
  });

  it("stays the same for a login", async () => {
    fetchMock.mockResolvedValue(new Response("{}"));
    const countBefore = getRefreshActivityCount();

    await requestSupabaseAuth(passwordUrl);

    expect(getRefreshActivityCount()).toBe(countBefore);
  });
});
