/**
 * Node.js, Playwright, Redis and the Supabase CLI are named in several files,
 * but Dependabot changes only one of them (MEMORY D-162). These tests fail until all places name the
 * same version, so an update cannot leave a place behind.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

import packageJson from "@/package.json";

const repositoryFolder = path.resolve(__dirname, "../../..");

/**
 * Find every version that a file names now. Rows of a change log start with
 * a date; they tell the history and keep their old versions.
 *
 * @param filePath - The file, from the repository root.
 * @param versionPattern - A global pattern whose first group is the version.
 * @returns The versions in the order of the file.
 */
function findVersions(filePath: string, versionPattern: RegExp): string[] {
  const currentText = readFileSync(path.join(repositoryFolder, filePath), "utf8")
    .split("\n")
    .filter((line) => !/^\| \d{4}-\d{2}-\d{2} \|/.test(line))
    .join("\n");
  return [...currentText.matchAll(versionPattern)].map((match) => match[1]);
}

const workflowPaths = [
  ".github/workflows/ci.yml",
  ".github/workflows/deploy.yml",
];

describe("pinned versions", () => {
  it("test_node_version_is_the_same_in_all_places", () => {
    const [imageVersion] = findVersions(
      "client_side/Dockerfile",
      /^FROM node:([\d.]+)-/gm,
    );

    expect(imageVersion).toMatch(/^\d+\.\d+\.\d+$/);
    for (const workflowPath of workflowPaths) {
      const setupSteps = findVersions(
        workflowPath,
        /uses: (actions\/setup-node)@/g,
      );
      expect(setupSteps.length).toBeGreaterThan(0);
      // Every job that installs Node.js names the version.
      expect(findVersions(workflowPath, /node-version: "([^"]+)"/g)).toEqual(
        setupSteps.map(() => imageVersion),
      );
    }
    expect(findVersions("docs/ARCHITECTURE.md", /node:([\d.]+)-/g)).toEqual([
      imageVersion,
    ]);
  });

  it("test_redis_version_is_the_same_in_all_places", () => {
    const redisVersions = [
      "docker-compose.yml",
      "docker-compose.full-stack-tests.yml",
      ".github/workflows/ci.yml",
    ].map((filePath) => findVersions(filePath, /image: redis:([\d.]+)-alpine/g));

    expect(redisVersions[0]).toHaveLength(1);
    for (const versionsOfFile of redisVersions) {
      expect(new Set(versionsOfFile)).toEqual(new Set(redisVersions[0]));
    }
  });

  it("test_supabase_cli_version_is_the_same_in_all_places", () => {
    const [readmeVersion] = findVersions(
      "README.md",
      /tested with version \*\*([\d.]+)\*\*/g,
    );

    expect(readmeVersion).toMatch(/^\d+\.\d+\.\d+$/);
    for (const workflowPath of workflowPaths) {
      const cliVersions = findVersions(
        workflowPath,
        /uses: supabase\/setup-cli@.*\n\s+with:\n\s+version: "([^"]+)"/g,
      );
      expect(new Set(cliVersions)).toEqual(new Set([readmeVersion]));
    }
  });

  it("test_playwright_version_is_the_same_in_all_places", () => {
    const packageVersion = packageJson.devDependencies["@playwright/test"];
    const imagePattern = /playwright:v([\d.]+)/g;
    const digestPattern = /playwright:v[\d.]+@(sha256:[0-9a-f]{64})/g;
    const workflowPath = ".github/workflows/ci.yml";
    const configPath = "client_side/playwright.visual.config.ts";

    expect(packageVersion).toMatch(/^\d+\.\d+\.\d+$/);
    expect({
      workflow: findVersions(workflowPath, imagePattern),
      config: findVersions(configPath, imagePattern),
      startScript: findVersions(
        "client_side/tests/visual/support/start-browser-server.sh",
        /playwright@([\d.]+)/g,
      ),
      architecture: findVersions("docs/ARCHITECTURE.md", imagePattern),
      rules: findVersions("docs/RULES.md", imagePattern),
    }).toEqual({
      workflow: [packageVersion],
      config: [packageVersion],
      startScript: [packageVersion],
      architecture: [packageVersion],
      rules: [packageVersion],
    });

    // The digest decides which image really starts, not the version.
    const workflowDigests = findVersions(workflowPath, digestPattern);
    expect(workflowDigests).toHaveLength(1);
    expect(findVersions(configPath, digestPattern)).toEqual(workflowDigests);
  });
});
