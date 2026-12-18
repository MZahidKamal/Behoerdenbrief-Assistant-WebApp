/**
 * Unit tests for the shared form field helpers (UI_DESIGN §11; MEMORY
 * D-240): the description ids and the mousedown fix.
 */
import type { MouseEvent as ReactMouseEvent } from "react";
import { describe, expect, it, vi } from "vitest";

import { joinDescriptionIds, keepFieldFocusOnMouseDown } from "@/lib/form-fields";

describe("joinDescriptionIds", () => {
  it("test_join_description_ids_joins_present_ids_with_a_space", () => {
    // Act and Assert
    expect(joinDescriptionIds(["field-hint", false, "field-error"])).toBe(
      "field-hint field-error",
    );
  });

  it("test_join_description_ids_gives_undefined_without_ids", () => {
    // Act and Assert
    expect(joinDescriptionIds([false, false])).toBeUndefined();
  });
});

describe("keepFieldFocusOnMouseDown", () => {
  it("test_keep_field_focus_on_mouse_down_prevents_the_default_action", () => {
    // Arrange: only preventDefault is used.
    const preventDefault = vi.fn();
    const mouseDownEvent = {
      preventDefault,
    } as unknown as ReactMouseEvent<HTMLButtonElement>;

    // Act
    keepFieldFocusOnMouseDown(mouseDownEvent);

    // Assert
    expect(preventDefault).toHaveBeenCalledTimes(1);
  });
});
