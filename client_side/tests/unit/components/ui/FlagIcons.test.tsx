/**
 * Component tests for the round flag icons of the language switch.
 */
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  BangladeshFlagIcon,
  UnitedKingdomFlagIcon,
} from "@/components/ui/FlagIcons";

describe("FlagIcons", () => {
  it.each([
    ["UnitedKingdomFlagIcon", UnitedKingdomFlagIcon],
    ["BangladeshFlagIcon", BangladeshFlagIcon],
  ])(
    "test_render_flag_icon_hides_flag_from_screen_readers_when_rendered_%s",
    (_flagName, FlagIcon) => {
      // Act
      const { container } = render(<FlagIcon />);

      // Assert
      const flagWrapper = container.firstElementChild;
      expect(flagWrapper?.getAttribute("aria-hidden")).toBe("true");
      expect(flagWrapper?.querySelector("svg")).not.toBeNull();
    },
  );

  it("test_render_flag_icon_replaces_default_size_when_size_class_is_given", () => {
    // Act
    const { container } = render(<BangladeshFlagIcon className="size-4" />);

    // Assert
    const flagWrapper = container.firstElementChild;
    expect(flagWrapper?.classList).toContain("size-4");
    expect(flagWrapper?.classList).not.toContain("size-5");
  });
});
