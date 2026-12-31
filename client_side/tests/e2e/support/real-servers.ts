/**
 * Real local servers in place of Supabase Auth and the backend API, for the
 * E2E tests that count which requests arrive (SECURITY §4.2). A request that
 * `page.route` answers never leaves the browser, and Playwright then answers
 * the CORS preflight itself, so a mock cannot show a request that a new page
 * ended.
 *
 * The addresses are fixed in the build (playwright.config.ts), and tests run
 * in parallel. So each test starts its servers on free ports and its own
 * browser, whose `--host-resolver-rules` lead the two fixed addresses there.
 * No other test can see these servers.
 */
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";

import {
  chromium,
  devices,
  expect,
  test as playwrightTest,
} from "@playwright/test";

import { caseListPath } from "@/tests/support/letter-case";

// The invented public addresses of playwright.config.ts.
const authServerAddress = "127.0.0.1:54399";
const apiServerAddress = "127.0.0.1:54398";

/** What a server answers to one kind of request. */
export type LocalAnswer = { status: number; body?: unknown };

/** One request that arrived, for an answer that depends on it. */
export type LocalRequest = {
  method: string;
  path: string;
  /** The user in the bearer token, or null without a token. */
  userId: string | null;
  /** The JSON body, or null. */
  body: unknown;
};

/** One local server; a test changes its fields. */
export type LocalServer = {
  /** The answers by method and path, for example `GET /api/v1/me`. */
  answers: Record<string, LocalAnswer>;
  /**
   * Gives an answer that depends on the request, or undefined for the fixed
   * one in `answers`.
   */
  answerRequest: ((request: LocalRequest) => LocalAnswer | undefined) | null;
  /** The time before each answer, also before the one to a preflight. */
  delayInMilliseconds: number;
  /** A path whose requests never get an answer. */
  silentPath: string | null;
  /** True when every connection breaks, as without a network. */
  isUnreachable: boolean;
  /** Method, path and query of each request that arrived, no preflights. */
  arrivedRequests: string[];
  /** The part of `arrivedRequests` that had no `Authorization` header. */
  requestsWithoutToken: string[];
  /**
   * How many of the next requests get no answer, by method and path. The
   * server has worked on them, and only their answers are lost.
   */
  lostAnswerCounts: Record<string, number>;
  /** A path whose answers start, but whose bodies never end. */
  endlessBodyPath: string | null;
  /**
   * Hold the answers to one method and path, for example `PATCH /api/v1/me`.
   *
   * @returns A function that lets the held answers go.
   */
  holdAnswers: (requestKey: string) => () => void;
};

/** The two servers of one test. */
export type RealServers = { auth: LocalServer; api: LocalServer };

/** Read the user from an invented token, which nobody has signed. */
function readUserId(authorization: string | undefined): string | null {
  const payloadPart = authorization?.split(".")[1];
  if (payloadPart === undefined) {
    return null;
  }
  const payload = JSON.parse(
    Buffer.from(payloadPart, "base64url").toString(),
  ) as { sub: string };
  return payload.sub;
}

/** Start one server on a free port; a test can replace a default answer. */
async function startLocalServer(
  defaultAnswers: Record<string, LocalAnswer> = {},
): Promise<{
  localServer: LocalServer;
  port: number;
  unknownRequests: string[];
  stop: () => void;
}> {
  // What the held answers of a method and path wait for.
  const answerHolds = new Map<string, Promise<void>>();
  const localServer: LocalServer = {
    answers: {},
    answerRequest: null,
    delayInMilliseconds: 0,
    silentPath: null,
    isUnreachable: false,
    arrivedRequests: [],
    requestsWithoutToken: [],
    lostAnswerCounts: {},
    endlessBodyPath: null,
    holdAnswers: (requestKey) => {
      const hold = Promise.withResolvers<void>();
      answerHolds.set(requestKey, hold.promise);
      return () => {
        answerHolds.delete(requestKey);
        hold.resolve();
      };
    },
  };
  const unknownRequests: string[] = [];

  const server = createServer(async (request, response) => {
    if (localServer.isUnreachable) {
      request.socket.destroy();
      return;
    }
    const method = request.method ?? "";
    const url = new URL(request.url ?? "/", "http://127.0.0.1");
    const isPreflight = method === "OPTIONS";
    // An upload is read to its end, or the browser would see a broken one.
    const readBody = new Promise<string>((resolve) => {
      const parts: Buffer[] = [];
      request.on("data", (part: Buffer) => parts.push(part));
      request.on("end", () => resolve(Buffer.concat(parts).toString()));
    });
    if (!isPreflight) {
      const arrivedRequest = `${method} ${url.pathname}${url.search}`;
      localServer.arrivedRequests.push(arrivedRequest);
      if (request.headers.authorization === undefined) {
        localServer.requestsWithoutToken.push(arrivedRequest);
      }
    }
    if (url.pathname === localServer.silentPath) {
      return;
    }

    const requestKey = `${method} ${url.pathname}`;
    let requestAnswer: LocalAnswer | undefined;
    if (localServer.answerRequest !== null && !isPreflight) {
      const bodyText = await readBody;
      requestAnswer = localServer.answerRequest({
        method,
        path: url.pathname,
        userId: readUserId(request.headers.authorization),
        body: bodyText === "" ? null : JSON.parse(bodyText),
      });
    }
    const lostAnswerCount = localServer.lostAnswerCounts[requestKey] ?? 0;
    if (lostAnswerCount > 0) {
      localServer.lostAnswerCounts[requestKey] = lostAnswerCount - 1;
      return;
    }
    const answer = isPreflight
      ? { status: 204 }
      : (requestAnswer ??
        localServer.answers[requestKey] ??
        defaultAnswers[requestKey]);
    if (answer === undefined) {
      unknownRequests.push(requestKey);
    }
    const { status, body }: LocalAnswer = answer ?? { status: 404 };
    const sendAnswer = () => {
      response.writeHead(status, {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET, POST, PATCH, DELETE",
        "Access-Control-Allow-Headers":
          request.headers["access-control-request-headers"] ?? "*",
        "Content-Type": "application/json",
      });
      if (!isPreflight && url.pathname === localServer.endlessBodyPath) {
        response.write("{");
        return;
      }
      response.end(body === undefined ? undefined : JSON.stringify(body));
    };
    const hold = answerHolds.get(requestKey);
    if (hold !== undefined) {
      void hold.then(sendAnswer);
      return;
    }
    setTimeout(sendAnswer, localServer.delayInMilliseconds);
  });
  await new Promise<void>((resolve) => {
    server.listen(0, "127.0.0.1", resolve);
  });

  return {
    localServer,
    port: (server.address() as AddressInfo).port,
    unknownRequests,
    stop: () => {
      server.close();
      server.closeAllConnections();
    },
  };
}

/** The servers, and the ports for the browser of the test. */
type RealServerFixtures = {
  servers: RealServers;
  hostResolverRules: { value: string };
};

/** The Playwright `test` with real servers and a browser that finds them. */
export const test = playwrightTest.extend<RealServerFixtures>({
  hostResolverRules: async ({}, runTest) => {
    await runTest({ value: "" });
  },

  servers: async ({ hostResolverRules }, runTest) => {
    const auth = await startLocalServer();
    // The home page asks for the cases; by default there are none.
    const api = await startLocalServer({
      [`GET ${caseListPath}`]: { status: 200, body: { items: [] } },
    });
    hostResolverRules.value = [
      `MAP ${authServerAddress} 127.0.0.1:${auth.port}`,
      `MAP ${apiServerAddress} 127.0.0.1:${api.port}`,
    ].join(", ");

    await runTest({ auth: auth.localServer, api: api.localServer });

    auth.stop();
    api.stop();
    expect(
      [...auth.unknownRequests, ...api.unknownRequests],
      "requests that no answer was set for",
    ).toEqual([]);
  },

  // The servers start first, so their ports are known here.
  context: async ({ servers, hostResolverRules, baseURL }, runTest) => {
    expect(servers).toBeDefined();
    const browser = await chromium.launch({
      args: [`--host-resolver-rules=${hostResolverRules.value}`],
    });
    const context = await browser.newContext({
      ...devices["Desktop Chrome"],
      baseURL,
    });
    await runTest(context);
    await browser.close();
  },
});

export { expect };
