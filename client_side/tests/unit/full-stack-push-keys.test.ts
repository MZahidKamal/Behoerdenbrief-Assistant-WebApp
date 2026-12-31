/**
 * The invented push keys of the full-stack tests (TASKS T-365). The browser
 * can turn push on only with the public key of the API, and the worker must
 * stay without keys, so the stack can never send a push message.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const repositoryFolder = path.resolve(__dirname, "../../..");

/** Read a file of the repository. */
function readRepositoryFile(filePath: string): string {
  return readFileSync(path.join(repositoryFolder, filePath), "utf8");
}

/**
 * Cut the text of the Compose file into the shared part and its services.
 *
 * @returns The text of each part, by its name.
 */
function readComposeParts(): Record<string, string> {
  const [sharedPart, services] = readRepositoryFile(
    "docker-compose.full-stack-tests.yml",
  )
    .replaceAll("\r\n", "\n")
    .split("\nservices:\n");
  const parts = services.split(/^ {2}(\w+):\n/m).slice(1);
  const partsByName: Record<string, string> = { shared: sharedPart };
  for (let index = 0; index < parts.length; index += 2) {
    partsByName[parts[index]] = parts[index + 1];
  }
  return partsByName;
}

describe("push keys of the full-stack tests", () => {
  it("test_web_app_and_api_have_the_same_public_key", () => {
    const [, publicKey] =
      /VAPID_PUBLIC_KEY: (\S+)/.exec(readComposeParts().server) ?? [];

    expect(publicKey).toMatch(/^[\w-]{87}$/);
    expect(
      readRepositoryFile("client_side/playwright.full-stack.config.ts"),
    ).toMatch(new RegExp(`NEXT_PUBLIC_VAPID_PUBLIC_KEY:\\s+"${publicKey}"`));
  });

  it("test_only_the_api_has_push_keys", () => {
    const partsWithKeys = Object.entries(readComposeParts())
      .filter(([, text]) => /^\s*VAPID_/m.test(text))
      .map(([name]) => name);

    expect(Object.keys(readComposeParts())).toContain("worker");
    expect(partsWithKeys).toEqual(["server"]);
  });
});
