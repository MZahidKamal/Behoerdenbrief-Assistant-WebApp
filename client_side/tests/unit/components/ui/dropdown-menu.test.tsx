/**
 * Component tests for the shared dropdown menu with radio items.
 * The tests use neutral example labels ("Day", "Week"); real UI text
 * always comes from the message files.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

/**
 * Render a menu with the items "Day" (chosen) and "Week", and open it.
 *
 * @param handleValueChange - Receives the value of a newly chosen item.
 */
function renderOpenPeriodMenu(handleValueChange = vi.fn()) {
  render(
    <DropdownMenu>
      <DropdownMenuTrigger>Period</DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuRadioGroup value="day" onValueChange={handleValueChange}>
          <DropdownMenuRadioItem value="day" closeOnClick>
            Day
          </DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="week" closeOnClick>
            Week
          </DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Period" }));
}

describe("DropdownMenu", () => {
  it("test_click_dropdown_trigger_shows_radio_items_when_menu_is_closed", () => {
    // Act
    renderOpenPeriodMenu();

    // Assert
    expect(screen.getByRole("menu")).toBeDefined();
    expect(screen.getAllByRole("menuitemradio")).toHaveLength(2);
  });

  it("test_open_dropdown_menu_marks_only_chosen_item_checked_when_value_is_day", () => {
    // Act
    renderOpenPeriodMenu();

    // Assert
    const dayItem = screen.getByRole("menuitemradio", { name: "Day" });
    const weekItem = screen.getByRole("menuitemradio", { name: "Week" });
    expect(dayItem.getAttribute("aria-checked")).toBe("true");
    expect(dayItem.querySelector("svg")).not.toBeNull();
    expect(weekItem.getAttribute("aria-checked")).toBe("false");
    expect(weekItem.querySelector("svg")).toBeNull();
  });

  it("test_click_dropdown_radio_item_calls_value_change_when_other_item_is_chosen", () => {
    // Arrange
    const handleValueChange = vi.fn();
    renderOpenPeriodMenu(handleValueChange);

    // Act
    fireEvent.click(screen.getByRole("menuitemradio", { name: "Week" }));

    // Assert
    expect(handleValueChange).toHaveBeenCalledTimes(1);
    expect(handleValueChange.mock.calls[0][0]).toBe("week");
  });

  it("test_click_dropdown_radio_item_closes_menu_when_close_on_click_is_set", async () => {
    // Arrange
    renderOpenPeriodMenu();

    // Act
    fireEvent.click(screen.getByRole("menuitemradio", { name: "Week" }));

    // Assert
    await waitFor(() => {
      expect(screen.queryByRole("menu")).toBeNull();
    });
  });

  it("test_open_dropdown_menu_uses_v1_1_radius_and_shadow_when_open", () => {
    // Act
    renderOpenPeriodMenu();

    // Assert: spec.md §5.4 and §5.5, 10px corners and the menu shadow.
    const menuClassNames = Array.from(screen.getByRole("menu").classList);
    expect(menuClassNames).toContain("rounded-input");
    expect(menuClassNames).toContain("shadow-menu");
  });

  it("test_open_dropdown_menu_gives_chosen_item_accent_when_value_is_day", () => {
    // Act
    renderOpenPeriodMenu();

    // Assert: design.html, the chosen item has the accent background.
    const dayItem = screen.getByRole("menuitemradio", { name: "Day" });
    expect(dayItem.hasAttribute("data-checked")).toBe(true);
    expect(Array.from(dayItem.classList)).toContain("data-checked:bg-accent");
  });
});
