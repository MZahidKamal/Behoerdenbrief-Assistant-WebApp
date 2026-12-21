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

  it.each([
    ["UnitedKingdomFlagIcon", UnitedKingdomFlagIcon, ["30", "15", "15"]],
    ["BangladeshFlagIcon", BangladeshFlagIcon, ["10", "6", "6"]],
  ])(
    "test_render_flag_icon_clips_flag_inside_svg_to_centred_circle_%s",
    (_flagName, FlagIcon, [centreX, centreY, radius]) => {
      // Act
      const { container } = render(<FlagIcon />);

      // Assert: the flag is cut to a circle by an SVG clip path in the
      // middle of the visible square, not by a CSS overflow clip, so it
      // renders the same on every load (TASKS T-439). The ring stays.
      const flagWrapper = container.firstElementChild;
      expect(flagWrapper?.classList).not.toContain("overflow-hidden");
      expect(Array.from(flagWrapper?.classList ?? [])).toEqual(
        expect.arrayContaining(["rounded-full", "ring-1", "ring-border"]),
      );
      const clipCircle = flagWrapper?.querySelector("svg clipPath > circle");
      expect(clipCircle?.getAttribute("cx")).toBe(centreX);
      expect(clipCircle?.getAttribute("cy")).toBe(centreY);
      expect(clipCircle?.getAttribute("r")).toBe(radius);
      const clipPathId = clipCircle?.parentElement?.getAttribute("id");
      const clippedGroup = flagWrapper?.querySelector("svg > g");
      expect(clippedGroup?.getAttribute("clip-path")).toBe(
        `url(#${clipPathId})`,
      );
    },
  );

  it("test_render_flag_icon_gives_each_flag_its_own_clip_path_id", () => {
    // Act: the trigger and the open menu can show the same flag twice.
    const { container } = render(
      <>
        <UnitedKingdomFlagIcon />
        <UnitedKingdomFlagIcon />
      </>,
    );

    // Assert
    const clipPathIds = Array.from(container.querySelectorAll("clipPath")).map(
      (clipPath) => clipPath.getAttribute("id"),
    );
    expect(clipPathIds).toHaveLength(2);
    expect(clipPathIds[0]).toMatch(/^flag-clip-[A-Za-z0-9_-]+$/);
    expect(new Set(clipPathIds).size).toBe(2);
  });
});
