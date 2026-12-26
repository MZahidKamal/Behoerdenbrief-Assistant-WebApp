/**
 * A small fake of `/api/v1/letters` for the E2E tests of the upload. It is a
 * real HTTP server on this computer: a mocked answer of Playwright never
 * sends the files, so it shows no progress and cannot lose the connection.
 */
import { createServer, type IncomingMessage } from "node:http";
import type { AddressInfo } from "node:net";

import type { Page } from "@playwright/test";

import { apiBaseUrl } from "@/tests/e2e/support/mock-api";

const lettersUrl = `${apiBaseUrl}/api/v1/letters`;

/** What the server does with the next uploads. */
export type UploadBehaviour =
  /** Save the letter and answer 202. */
  | { kind: "accept" }
  /** Answer with an error of the API. */
  | { kind: "refuse"; status: number; code: string; filePosition?: number }
  /** Read everything, then cut the connection; the letter is saved or not. */
  | { kind: "loseAnswer"; isLetterSaved: boolean };

/** The fake server of one test. */
export type LettersServer = {
  behaviour: UploadBehaviour;
  /**
   * True keeps a connection open after an answer, like the real server. When
   * a used connection is cut before the answer, Chromium sends the request a
   * second time by itself; no page can see or stop that. False gives each
   * upload a new connection.
   */
  isConnectionKept: boolean;
  /** True lets each look for the letter lose its connection. */
  isListBroken: boolean;
  /** Read only this many bytes of an upload; the rest waits. */
  readLimit: number;
  /** Read the rest of the waiting upload. */
  readTheRest: () => void;
  /** True holds the answer of an upload until `giveAnswer`. */
  isAnswerHeld: boolean;
  giveAnswer: () => void;
  /** The number of uploads that began. */
  startedUploadCount: number;
  /** The key of each upload that began, in their order. */
  uploadKeys: (string | undefined)[];
  /** The files of each upload that came completely. */
  uploads: File[][];
  /** Count the letters, with the older one from the start. */
  getLetterCount: () => number;
};

/** Read the files of a form from the bytes of a request. */
async function readSentFiles(
  request: IncomingMessage,
  body: Buffer<ArrayBuffer>,
): Promise<File[]> {
  const form = await new Response(body, {
    headers: { "Content-Type": request.headers["content-type"] ?? "" },
  }).formData();
  return form.getAll("pages") as File[];
}

/**
 * Start the server and send the requests of the page for letters to it. It
 * stops when the page closes. It already has one older letter.
 *
 * @param page - The Playwright page.
 * @returns The server; a test changes its fields.
 */
export async function startLettersServer(page: Page): Promise<LettersServer> {
  const letters = [buildLetter(1)];
  // Like the real server: one key has one letter.
  const lettersByKey = new Map<string, ReturnType<typeof buildLetter>>();
  let letAnswerGo = () => undefined as void;
  let letReadingGo = () => undefined as void;
  const lettersServer: LettersServer = {
    behaviour: { kind: "accept" },
    isConnectionKept: false,
    isListBroken: false,
    readLimit: Number.POSITIVE_INFINITY,
    // Both also work when the server does not wait yet.
    readTheRest: () => {
      lettersServer.readLimit = Number.POSITIVE_INFINITY;
      letReadingGo();
    },
    isAnswerHeld: false,
    giveAnswer: () => {
      lettersServer.isAnswerHeld = false;
      letAnswerGo();
    },
    startedUploadCount: 0,
    uploadKeys: [],
    uploads: [],
    getLetterCount: () => letters.length,
  };

  function buildLetter(number: number) {
    return {
      id: `00000000-0000-4000-8000-00000000000${number}`,
      transaction_number: `V-2026-00000${number}`,
      processing_status: "queued",
      created_at: `2026-12-25T10:0${number}:00Z`,
    };
  }

  /** Read an upload, and wait in the middle when the test wants it. */
  async function readBody(
    request: IncomingMessage,
  ): Promise<Buffer<ArrayBuffer>> {
    const chunks: Buffer[] = [];
    let readBytes = 0;
    let hasWaited = false;
    for await (const chunk of request as AsyncIterable<Buffer>) {
      chunks.push(chunk);
      readBytes += chunk.length;
      if (!hasWaited && readBytes >= lettersServer.readLimit) {
        hasWaited = true;
        await new Promise<void>((resolve) => {
          letReadingGo = resolve;
        });
      }
    }
    return Buffer.concat(chunks);
  }

  const server = createServer((request, response) => {
    function answer(status: number, body?: unknown): void {
      response.writeHead(status, {
        Connection: lettersServer.isConnectionKept ? "keep-alive" : "close",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers":
          "authorization, accept, content-type, idempotency-key",
        "Content-Type": "application/json",
      });
      response.end(body === undefined ? undefined : JSON.stringify(body));
    }

    async function takeUpload(): Promise<void> {
      lettersServer.startedUploadCount += 1;
      const uploadKey = request.headers["idempotency-key"]?.toString();
      lettersServer.uploadKeys.push(uploadKey);
      const body = await readBody(request);
      if (uploadKey === undefined) {
        answer(422, { status: 422, code: "validation_failed" });
        return;
      }
      const knownLetter = lettersByKey.get(uploadKey);
      if (knownLetter !== undefined) {
        answer(202, knownLetter);
        return;
      }
      lettersServer.uploads.push(await readSentFiles(request, body));
      if (lettersServer.isAnswerHeld) {
        await new Promise<void>((resolve) => {
          letAnswerGo = resolve;
        });
      }

      const { behaviour } = lettersServer;
      if (behaviour.kind === "refuse") {
        answer(behaviour.status, {
          type: "about:blank",
          title: "Invented E2E error",
          status: behaviour.status,
          instance: "/api/v1/letters",
          code: behaviour.code,
          file_position: behaviour.filePosition,
        });
        return;
      }
      if (behaviour.kind === "accept" || behaviour.isLetterSaved) {
        letters.unshift(buildLetter(letters.length + 1));
        lettersByKey.set(uploadKey, letters[0]);
      }
      if (behaviour.kind === "loseAnswer") {
        request.socket.destroy();
        return;
      }
      answer(202, letters[0]);
    }

    if (request.method === "OPTIONS") {
      answer(204);
    } else if (request.method === "POST") {
      // A stopped upload ends the reading with an error; nothing to do.
      takeUpload().catch(() => undefined);
    } else if (lettersServer.isListBroken) {
      request.socket.destroy();
    } else {
      const { searchParams } = new URL(request.url ?? "/", apiBaseUrl);
      const uploadKey = searchParams.get("upload_key");
      const foundLetter = lettersByKey.get(uploadKey ?? "");
      const items = foundLetter === undefined ? [] : [foundLetter];
      const shownLetters = uploadKey === null ? letters : items;
      answer(200, {
        items: shownLetters.slice(0, 1),
        page: 1,
        page_size: 1,
        total_items: shownLetters.length,
        total_pages: shownLetters.length,
      });
    }
  });
  await new Promise<void>((resolve) => {
    server.listen(0, "127.0.0.1", resolve);
  });
  page.once("close", () => {
    server.close();
    server.closeAllConnections();
  });

  const { port } = server.address() as AddressInfo;
  await page.route(
    (url) => `${url.origin}${url.pathname}` === lettersUrl,
    async (route) => {
      await route.continue({
        url: route.request().url().replace(apiBaseUrl, `http://127.0.0.1:${port}`),
      });
    },
  );
  return lettersServer;
}
