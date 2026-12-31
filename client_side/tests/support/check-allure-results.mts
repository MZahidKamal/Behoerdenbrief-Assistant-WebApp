/**
 * Search the Allure results of the Playwright tests before CI uploads them
 * (RULES §10.3, MEMORY D-167): the artifacts of a public repository can be
 * read by others. The output is only counts, never a found text.
 *
 *   node tests/support/check-allure-results.mts allure-results/e2e
 *
 * It ends with exit code 1 when something is found or there are no results.
 * Node.js runs this file directly, so it imports only parts of Node.js.
 */
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { homedir, hostname } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const pngStart = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

const forbiddenTexts: Record<string, RegExp> = {
  "session tokens": /eyJ[\w-]{10,}|\bBearer\s|\b(access|refresh)_token\b/g,
  "links with a token": /\btoken_hash=/g,
  keys: /\bsb_(secret|publishable)_|\bB[\w-]{86}(?![\w-])|PRIVATE KEY/g,
  "typed passwords and setup keys":
    /invented[- ][\w -]*(password|passphrase|token)|\blong-passphrase|INVENTED\w*SECRET/gi,
  "6-digit codes": /(?<![\w.-])\d{6}(?![\w.-])/g,
  "request headers":
    /\b(authorization|apikey|set-cookie|cookie|x-client-info)\b"?\s*[:=]/gi,
  "steps of the browser API":
    /"name":\s*"(fill|type|press|click|goto|navigate|locator\.|page\.|expect)[ .("]/gi,
  "paths of a computer":
    /\b[a-z]:\/(?!\/)|(?<![\w.])\/(home|Users|root|tmp|runner)\//gi,
};

/**
 * Count everything in a results folder that must not be there.
 *
 * @param resultsFolder - The folder with the results of one run.
 * @returns The number of tests and bytes, and the number of finds per kind.
 */
export function countForbiddenContent(resultsFolder: string): {
  testCount: number;
  fileCount: number;
  byteCount: number;
  findCounts: Record<string, number>;
} {
  const findCounts: Record<string, number> = {
    "files that are no result and no PNG picture": 0,
    "name of this computer or its user folder": 0,
    ...Object.fromEntries(Object.keys(forbiddenTexts).map((kind) => [kind, 0])),
  };
  const ownNames = [hostname(), homedir(), process.cwd()].map((name) =>
    name.replaceAll("\\", "/").toLowerCase(),
  );
  // A run that stops before the first test writes no folder.
  const files = existsSync(resultsFolder)
    ? readdirSync(resultsFolder, { recursive: true, withFileTypes: true }).filter(
        (entry) => !entry.isDirectory(),
      )
    : [];
  let testCount = 0;
  let byteCount = 0;

  for (const { parentPath, name } of files) {
    const content = readFileSync(path.join(parentPath, name));
    byteCount += content.length;
    if (name.endsWith(".png") && content.subarray(0, 8).equals(pngStart)) {
      continue;
    }
    if (name.endsWith("-result.json")) {
      testCount += 1;
    } else {
      findCounts["files that are no result and no PNG picture"] += 1;
    }
    // In JSON a backslash is written twice.
    const text = content.toString("utf8").replace(/\\\\?(?!["n])/g, "/");
    const lowerCaseText = text.toLowerCase();
    findCounts["name of this computer or its user folder"] += ownNames.filter(
      (ownName) => lowerCaseText.includes(ownName),
    ).length;
    for (const [kind, pattern] of Object.entries(forbiddenTexts)) {
      findCounts[kind] += [...text.matchAll(pattern)].length;
    }
  }
  return { testCount, fileCount: files.length, byteCount, findCounts };
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const counts = countForbiddenContent(process.argv[2]);
  console.log(JSON.stringify(counts, null, 2));
  const findCount = Object.values(counts.findCounts).reduce(
    (sum, count) => sum + count,
    0,
  );
  if (counts.testCount === 0 || findCount > 0) {
    console.log("::error::The Allure results must not be uploaded.");
    process.exitCode = 1;
  }
}
