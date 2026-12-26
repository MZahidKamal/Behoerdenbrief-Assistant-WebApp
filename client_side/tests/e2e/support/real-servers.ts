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

// The invented public addresses of playwright.config.ts.
const authServerAddress = "127.0.0.1:54399";
const apiServerAddress = "127.0.0.1:54398";

/** What a server answers to one kind of request. */
export type LocalAnswer = { status: number; body?: unknown };

/** One local server; a test changes its fields. */
export type LocalServer = {
  /** The answers by method and path, for example `GET /api/v1/me`. */
  answers: Record<string, LocalAnswer>;
  /** The time before each answer, also before the one to a preflight. */
  delayInMilliseconds: number;
  /** A path whose requests never get an answer. */
  silentPath: string | null;
  /** Method, path and query of each request that arrived, no preflights. */
  arrivedRequests: string[];
};

/** The two servers of one test. */
export type RealServers = { auth: LocalServer; api: LocalServer };

/** Start one server on a free port. */
async function startLocalServer(): Promise<{
  localServer: LocalServer;
  port: number;
  unknownRequests: string[];
  stop: () => void;
}> {
  const localServer: LocalServer = {
    answers: {},
    delayInMilliseconds: 0,
    silentPath: null,
    arrivedRequests: [],
  };
  const unknownRequests: string[] = [];

  const server = createServer((request, response) => {
    const method = request.method ?? "";
    const url = new URL(request.url ?? "/", "http://127.0.0.1");
    const isPreflight = method === "OPTIONS";
    if (!isPreflight) {
      localServer.arrivedRequests.push(`${method} ${url.pathname}${url.search}`);
    }
    if (url.pathname === localServer.silentPath) {
      return;
    }

    const requestKey = `${method} ${url.pathname}`;
    const answer = isPreflight
      ? { status: 204 }
      : localServer.answers[requestKey];
    if (answer === undefined) {
      unknownRequests.push(requestKey);
    }
    const { status, body }: LocalAnswer = answer ?? { status: 404 };
    setTimeout(() => {
      response.writeHead(status, {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET, POST, PATCH, DELETE",
        "Access-Control-Allow-Headers":
          request.headers["access-control-request-headers"] ?? "*",
        "Content-Type": "application/json",
      });
      response.end(body === undefined ? undefined : JSON.stringify(body));
    }, localServer.delayInMilliseconds);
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
    const api = await startLocalServer();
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
