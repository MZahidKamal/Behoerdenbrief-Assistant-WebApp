/**
 * Tests for the text of an error summary link with a marked label. The
 * labels themselves are tested in the two forms that show them.
 */
import { describe, expect, it } from "vitest";

import { markLabelInText } from "@/features/profile/address-field-labels";

describe("markLabelInText", () => {
  it("test_mark_label_in_text_keeps_text_without_the_label", () => {
    // Act: a message that does not name its field.
    const markedText = markLabelInText("Please check the form.", {
      text: "City",
      content: "City",
    });

    // Assert
    expect(markedText).toBe("Please check the form.");
  });
});
