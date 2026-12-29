/**
 * Evidence for a test that ends by its time limit (MEMORY K-127): does the
 * page still answer, does the browser, and where does the page stand?
 *
 * A frozen page no longer answers most debugger commands. Two things still
 * work: the browser gives the processor time of each process, and a debugger
 * that was on before the freeze can stop an endless loop and give its call
 * stack. So the recorder opens one debugger session for each page at its
 * start, without waiting for it.
 *
 * Nothing here may change the result of a test, so every step has its own
 * short limit and no step throws. The evidence holds no texts of the page, no
 * field values and no query parts of addresses.
 */
import { readdir, readFile } from "node:fs/promises";
import os from "node:os";

import type {
  Browser,
  BrowserContext,
  CDPSession,
  Page,
  Request,
} from "@playwright/test";

const stepLimitMilliseconds = 1_000;
const processorSampleMilliseconds = 500;
const maximumKeptEntries = 20;
const recorderName = "standstillRecorder";

/** One mouse or scroll event that the page has seen. */
type SeenPageEvent = { type: string; target: string; pageTime: string };

/** What the recorder keeps for one page while the test runs. */
type PageRecord = {
  page: Page;
  session: Promise<CDPSession | undefined>;
  events: SeenPageEvent[];
};

/** Give the result of a step, or undefined after its limit or an error. */
async function withLimit<Result>(
  step: Promise<Result>,
  milliseconds = stepLimitMilliseconds,
): Promise<Result | undefined> {
  let timer: NodeJS.Timeout | undefined;
  const limit = new Promise<undefined>((resolve) => {
    timer = setTimeout(() => resolve(undefined), milliseconds);
  });
  try {
    return await Promise.race([step.catch(() => undefined), limit]);
  } finally {
    clearTimeout(timer);
  }
}

/** Wait a fixed time. */
const waitFor = (milliseconds: number) =>
  new Promise<void>((resolve) => setTimeout(resolve, milliseconds));

/** Add an entry and keep only the newest ones. */
function keepNewest<Entry>(entries: Entry[], entry: Entry) {
  entries.push(entry);
  if (entries.length > maximumKeptEntries) {
    entries.shift();
  }
}

/** Give an address without its query and hash, which can hold a token. */
function removeQuery(address: string): string {
  try {
    const { protocol, origin, pathname } = new URL(address);
    return protocol.startsWith("http") ? origin + pathname : protocol;
  } catch {
    return "unknown address";
  }
}

/** Take e-mail addresses, query parts and long codes out of an error text. */
export function removeSecrets(text: string): string {
  return text
    .replace(/\?[^\s"')]+/g, "?[removed]")
    .replace(/[^\s"'<>@]+@[^\s"'<>@]+/g, "[removed]")
    .replace(/[\w.+/=-]{24,}/g, "[removed]")
    .slice(0, 300);
}

/**
 * Runs in every loaded document, in a world of its own that the page cannot see.
 * Sends the type and the target of each mouse and scroll event away at once,
 * because a frozen page can no longer be asked.
 */
const pageEventScript = `
  for (const type of [
    "pointermove", "pointerdown", "mousedown", "pointerup", "mouseup",
    "click", "scroll",
  ]) {
    window.addEventListener(type, (event) => {
      const target = event.target;
      window.${recorderName}?.(JSON.stringify({
        type,
        target: target instanceof Element
          ? target.tagName.toLowerCase() + (target.id ? "#" + target.id : "")
          : "document",
        pageTime: new Date(
          performance.timeOrigin + event.timeStamp,
        ).toISOString(),
      }));
    }, { capture: true, passive: true });
  }
`;

/** Gives the state of the page: ids only, never a text or a value. */
const pageStateExpression = `({
  readyState: document.readyState,
  scrollTop: Math.round(window.scrollY),
  focusedElement: document.activeElement
    ? document.activeElement.tagName.toLowerCase() +
      "#" + document.activeElement.id
    : null,
  busyElementIds: [...document.querySelectorAll('[aria-busy="true"]')]
    .slice(0, 10).map((element) => element.id),
  pressedElementId: [...document.querySelectorAll("button:active")]
    .map((element) => element.id)[0] ?? null,
})`;

/** Open the debugger session of a page and record its events. */
async function startSession(
  context: BrowserContext,
  page: Page,
  events: SeenPageEvent[],
): Promise<CDPSession | undefined> {
  try {
    const session = await context.newCDPSession(page);
    session.on("Runtime.bindingCalled", ({ name, payload }) => {
      if (name === recorderName) {
        keepNewest(events, JSON.parse(payload) as SeenPageEvent);
      }
    });
    // Sent together, in this order. A page that closes at once answers with
    // an error, which is no problem of the test.
    void Promise.allSettled([
      session.send("Debugger.enable"),
      session.send("Runtime.enable"),
      session.send("Runtime.addBinding", {
        name: recorderName,
        executionContextName: recorderName,
      }),
    ]);
    return session;
  } catch {
    return undefined;
  }
}

/** Record the events of the document that the page shows now. */
async function recordDocumentEvents(session: CDPSession | undefined) {
  try {
    const answer = await session?.send("Page.getFrameTree");
    if (session === undefined || answer === undefined) {
      return;
    }
    const { executionContextId } = await session.send(
      "Page.createIsolatedWorld",
      { frameId: answer.frameTree.frame.id, worldName: recorderName },
    );
    await session.send("Runtime.evaluate", {
      contextId: executionContextId,
      expression: pageEventScript,
    });
  } catch {
    // The page went on or was closed; its next document starts again.
  }
}

/** Give the processor time of each browser process, in seconds. */
async function readProcessorTimes(browserSession: CDPSession) {
  const answer = await withLimit(
    browserSession.send("SystemInfo.getProcessInfo"),
  );
  return answer?.processInfo;
}

/**
 * Give the state of each thread of a process, only on Linux: "R" is working,
 * "S" is waiting, and `waitsIn` names the place in the kernel.
 */
async function readThreadStates(processId: number) {
  const folder = `/proc/${processId}/task`;
  try {
    const threadIds = await readdir(folder);
    return await Promise.all(
      threadIds.map(async (threadId) => {
        const readPart = (name: string) =>
          readFile(`${folder}/${threadId}/${name}`, "utf8").catch(() => "?");
        const [name, statusLine, waitsIn] = await Promise.all([
          readPart("comm"),
          readPart("stat"),
          readPart("wchan"),
        ]);
        // The name stands in brackets and can hold spaces.
        const state = statusLine.slice(statusLine.lastIndexOf(")") + 2)[0];
        return `${threadId} ${name.trim()} ${state ?? "?"} ${waitsIn}`;
      }),
    );
  } catch {
    return undefined;
  }
}

/** Ask the browser which of its processes work and which stand still. */
async function readBrowserState(browser: Browser | null) {
  const browserSession =
    browser === null
      ? undefined
      : await withLimit(browser.newBrowserCDPSession());
  if (browserSession === undefined) {
    return { browserAnswers: false };
  }
  const before = await readProcessorTimes(browserSession);
  await waitFor(processorSampleMilliseconds);
  const after = await readProcessorTimes(browserSession);
  const processes = await Promise.all(
    (after ?? []).map(async ({ type, id, cpuTime }) => {
      const earlier = before?.find((process) => process.id === id);
      return {
        type,
        id,
        processorSecondsInHalfASecond:
          earlier === undefined
            ? null
            : Number((cpuTime - earlier.cpuTime).toFixed(3)),
        threads:
          type === "renderer"
            ? await withLimit(readThreadStates(id))
            : undefined,
      };
    }),
  );
  await withLimit(browserSession.detach());
  return { browserAnswers: after !== undefined, processes };
}

/** Stop the script of a frozen page and give its call stack. */
async function readCallStack(session: CDPSession) {
  const paused = new Promise<{ callFrameId: string; stack: string[] }>(
    (resolve) => {
      session.once("Debugger.paused", ({ callFrames }) => {
        resolve({
          callFrameId: callFrames[0]?.callFrameId ?? "",
          stack: callFrames
            .slice(0, maximumKeptEntries)
            .map(
              ({ functionName, url, location }) =>
                `${functionName || "(no name)"} ${removeQuery(url)}` +
                `:${location.lineNumber + 1}:${(location.columnNumber ?? 0) + 1}`,
            ),
        });
      });
    },
  );
  await withLimit(session.send("Debugger.pause"));
  const stop = await withLimit(paused);
  if (stop === undefined) {
    return undefined;
  }
  const pageState = await withLimit(
    session.send("Debugger.evaluateOnCallFrame", {
      callFrameId: stop.callFrameId,
      expression: pageStateExpression,
      returnByValue: true,
    }),
  );
  await withLimit(session.send("Debugger.resume"));
  return { stack: stop.stack, pageState: pageState?.result.value as unknown };
}

/** Measure for half a second which functions the page runs. */
async function readProfile(session: CDPSession) {
  await withLimit(session.send("Profiler.enable"));
  await withLimit(session.send("Profiler.start"));
  await waitFor(processorSampleMilliseconds);
  const answer = await withLimit(session.send("Profiler.stop"));
  return answer?.profile.nodes
    .filter(({ hitCount }) => (hitCount ?? 0) > 0)
    .sort((left, right) => (right.hitCount ?? 0) - (left.hitCount ?? 0))
    .slice(0, maximumKeptEntries)
    .map(
      ({ hitCount, callFrame }) =>
        `${hitCount} ${callFrame.functionName || "(no name)"} ` +
        `${removeQuery(callFrame.url)}:${callFrame.lineNumber + 1}`,
    );
}

/** Collect what one page still tells. */
async function readPageState({ page, session, events }: PageRecord) {
  const base = { address: removeQuery(page.url()), lastEvents: events };
  const pageSession = await withLimit(session);
  if (pageSession === undefined) {
    return { ...base, pageAnswers: "no debugger session" };
  }
  const answer = await withLimit(
    pageSession.send("Runtime.evaluate", {
      expression: pageStateExpression,
      returnByValue: true,
    }),
  );
  if (answer !== undefined) {
    return {
      ...base,
      pageAnswers: true,
      pageState: answer.result.value as unknown,
    };
  }
  const callStack = await readCallStack(pageSession);
  return {
    ...base,
    pageAnswers: false,
    callStack:
      callStack ?? "no answer: the page does not stand in a script of its own",
    profile:
      callStack === undefined
        ? ((await readProfile(pageSession)) ?? "no answer")
        : undefined,
  };
}

/** Give how busy the whole machine is. */
function readMachineLoad() {
  return {
    processors: os.cpus().length,
    // Always 0 on Windows.
    loadOfTheLastMinutes: os.loadavg(),
    freeMemoryInMebibytes: Math.round(os.freemem() / 1024 / 1024),
  };
}

/**
 * Record, for all pages of a browser context, what a standstill needs as
 * evidence. Call it before the first page opens.
 *
 * @param context - The browser context of the test.
 * @returns `collect`, which gives the evidence. It takes a few seconds, so
 *   call it only when the test has ended by its time limit.
 */
export function recordStandstillEvidence(context: BrowserContext) {
  const pageRecords: PageRecord[] = [];
  const openRequests = new Map<Request, string>();
  const errorTexts: string[] = [];

  context.on("page", (page) => {
    const events: SeenPageEvent[] = [];
    const session = startSession(context, page, events);
    pageRecords.push({ page, session, events });
    page.on("domcontentloaded", () => {
      void session.then(recordDocumentEvents);
    });
  });
  context.on("request", (request) => {
    openRequests.set(request, new Date().toISOString());
  });
  context.on("requestfinished", (request) => openRequests.delete(request));
  context.on("requestfailed", (request) => openRequests.delete(request));
  context.on("console", (message) => {
    if (message.type() === "error") {
      keepNewest(errorTexts, message.text());
    }
  });
  context.on("weberror", (webError) => {
    keepNewest(errorTexts, webError.error().message);
  });

  return {
    async collect() {
      const collectedAt = new Date().toISOString();
      const stillOpenRequests = [...openRequests].map(
        ([request, startedAt]) =>
          `${startedAt} ${request.method()} ${removeQuery(request.url())}`,
      );
      // The processor times come first: a pause would stop an endless loop.
      const browserState = await readBrowserState(context.browser());
      const pages = await Promise.all(
        pageRecords
          .filter(({ page }) => !page.isClosed())
          .map((pageRecord) => readPageState(pageRecord)),
      );
      return {
        collectedAt,
        machine: readMachineLoad(),
        ...browserState,
        pages,
        openRequests: stillOpenRequests,
        errors: errorTexts.map(removeSecrets),
      };
    },
  };
}
