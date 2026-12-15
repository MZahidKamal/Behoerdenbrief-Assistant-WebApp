/**
 * Unit tests for rules in app/globals.css that a component test cannot
 * see, because the tests do not load the CSS.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Folder of the client app, so the test can read app/globals.css.
const clientSideFolder = path.resolve(__dirname, "../../..");

// The rule that hides the password buttons of Microsoft Edge.
const edgePasswordButtonRulePattern =
  /input\[type="password"\]::-ms-reveal,\s*input\[type="password"\]::-ms-clear\s*\{\s*display:\s*none;\s*\}/;

describe("globals.css", () => {
  it("test_globals_css_hides_edge_password_reveal_and_clear", () => {
    // Arrange
    const globalsCss = readFileSync(
      path.join(clientSideFolder, "app/globals.css"),
      "utf8",
    );

    // Act
    const edgeRuleMatch = globalsCss.match(edgePasswordButtonRulePattern);

    // Assert: our own show and hide button is the only one (UI_DESIGN §11).
    expect(edgeRuleMatch).not.toBeNull();
  });
});
