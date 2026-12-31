/**
 * The label table of the Playwright tests is complete and true (RULES
 * §10.3): one line per spec file, and every story stands in its document.
 */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

import { labelsBySpecFile } from "@/tests/support/allure-labels";

const testsFolder = path.resolve(__dirname, "../..");
const documentsFolder = path.resolve(testsFolder, "../../docs");

/**
 * Check that a story names something that exists.
 *
 * @param story - A PRD id (`A-07`), or a document with a section, a screen
 *   or an entry (`UI_DESIGN §11`, `SCREENS S-09`, `MEMORY D-324`).
 * @returns Whether the document has it.
 */
function isInDocument(story: string): boolean {
  const [documentName, rule] = story.includes(" ")
    ? story.split(" ")
    : ["PRD", story];
  const text = readFileSync(
    path.join(documentsFolder, `${documentName}.md`),
    "utf8",
  );
  const escapedRule = rule.replace("§", "").replaceAll(".", "\\.");
  return rule.startsWith("§")
    ? new RegExp(`^#+ ${escapedRule}\\.? `, "m").test(text)
    : new RegExp(`^(#+|\\||-)[ *]*${escapedRule}\\b`, "m").test(text);
}

describe("Allure labels of the Playwright tests", () => {
  it("test_every_spec_file_has_one_line_and_every_line_a_file", () => {
    const specFiles = ["e2e", "full-stack"].flatMap((folder) =>
      readdirSync(path.join(testsFolder, folder), { recursive: true })
        .map((file) => `${folder}/${String(file).split(path.sep).join("/")}`)
        .filter((file) => file.endsWith(".spec.ts")),
    );
    expect(Object.keys(labelsBySpecFile).sort()).toEqual(specFiles.sort());
  });

  it("test_every_line_has_a_story_and_every_story_is_in_a_document", () => {
    const lines = Object.entries(labelsBySpecFile);
    expect(lines.filter(([, { stories }]) => stories.length === 0)).toEqual([]);
    const stories = new Set(lines.flatMap(([, labels]) => labels.stories));
    expect([...stories].filter((story) => !isInDocument(story))).toEqual([]);
  });

  it("test_story_check_refuses_an_unknown_id_and_an_unknown_section", () => {
    expect(["A-99", "UI_DESIGN §99", "SCREENS S-99"].map(isInDocument)).toEqual([
      false,
      false,
      false,
    ]);
  });
});
