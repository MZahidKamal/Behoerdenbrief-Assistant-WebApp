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
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
  focusTriggerAfterOutsidePress,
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

  it("test_open_dropdown_menu_uses_popover_surface_with_inner_ring", () => {
    // Act
    renderOpenPeriodMenu();

    // Assert: site-header v2.1 spec.md §2 `menu-surface`: 10px corners, a
    // 1px inner --border-strong ring with the menu shadow, and the
    // --popover surface (MEMORY D-305 Q3) in place of a border.
    const menuClassNames = Array.from(screen.getByRole("menu").classList);
    expect(menuClassNames).toEqual(
      expect.arrayContaining([
        "rounded-input",
        "bg-popover",
        "text-popover-foreground",
        "shadow-[inset_0_0_0_1px_var(--border-strong),var(--theme-shadow-menu)]",
      ]),
    );
    expect(menuClassNames).not.toContain("border");
    expect(menuClassNames).not.toContain("bg-card");
  });

  it("test_open_dropdown_menu_gives_chosen_item_primary_16_percent", () => {
    // Act
    renderOpenPeriodMenu();

    // Assert: design.html, the chosen item is --primary at 16 % and keeps
    // it while highlighted; other highlighted items get --accent.
    const dayItem = screen.getByRole("menuitemradio", { name: "Day" });
    expect(dayItem.hasAttribute("data-checked")).toBe(true);
    const dayItemClassNames = Array.from(dayItem.classList);
    expect(dayItemClassNames).toEqual(
      expect.arrayContaining([
        "data-checked:bg-primary/16",
        "data-highlighted:not-data-checked:bg-accent",
      ]),
    );
    expect(dayItemClassNames).not.toContain("data-checked:bg-accent");
  });

  it("test_dropdown_radio_item_is_36px_with_8px_corners_and_inner_focus", () => {
    // Act
    renderOpenPeriodMenu();

    // Assert: design.html, 36px items (44px on touch), 8px corners, 14px
    // text at 400 (text-body gives Bengali its 23px line) and the focus
    // outline 2px inside the item.
    const weekItem = screen.getByRole("menuitemradio", { name: "Week" });
    const weekItemClassNames = Array.from(weekItem.classList);
    expect(weekItemClassNames).toEqual(
      expect.arrayContaining([
        "min-h-9",
        "pointer-coarse:min-h-11",
        "rounded-menu-item",
        "px-2.5",
        "text-body",
        "font-normal",
        "focus-visible:-outline-offset-2",
      ]),
    );
    expect(weekItemClassNames).not.toContain("min-h-10");
  });

  it("test_dropdown_menu_fades_in_with_a_short_downward_move", () => {
    // Act
    renderOpenPeriodMenu();

    // Assert: design.html `animate-menu-in`: it fades in and moves down by
    // half the motion distance in 150ms; no motion with reduce motion.
    const menuClassNames = Array.from(screen.getByRole("menu").classList);
    expect(menuClassNames).toEqual(
      expect.arrayContaining([
        "duration-(--duration-fast)",
        "ease-enter",
        "data-starting-style:opacity-0",
        "data-starting-style:translate-y-[calc(var(--motion-distance)*-0.5)]",
        "motion-reduce:transition-none",
      ]),
    );
    expect(menuClassNames).not.toContain("data-starting-style:scale-95");
  });

  it("test_dropdown_menu_fades_out_and_moves_up_4px_when_it_closes", () => {
    // Act
    renderOpenPeriodMenu();

    // Assert: Design System v2.2 spec.md §3.6 item 1, `menu-out`: opacity
    // 1 → 0 and 4px up (half the motion distance) in 150ms with
    // --ease-exit; Base UI removes the menu after it.
    const menuClassNames = Array.from(screen.getByRole("menu").classList);
    expect(menuClassNames).toEqual(
      expect.arrayContaining([
        "duration-(--duration-fast)",
        "data-ending-style:opacity-0",
        "data-ending-style:translate-y-[calc(var(--motion-distance)*-0.5)]",
        "data-ending-style:ease-exit",
        "motion-reduce:transition-none",
      ]),
    );
  });

  it("test_dropdown_menu_items_are_2px_apart", () => {
    // Act
    renderOpenPeriodMenu();

    // Assert: Design System v2.2 spec.md §7, items 2px apart; the last
    // item has no space under it.
    const weekItem = screen.getByRole("menuitemradio", { name: "Week" });
    expect(Array.from(weekItem.classList)).toEqual(
      expect.arrayContaining(["mb-0.5", "last:mb-0"]),
    );
  });

  it("test_dropdown_menu_label_is_an_aria_hidden_eyebrow", () => {
    // Act
    render(
      <DropdownMenu>
        <DropdownMenuTrigger>Period</DropdownMenuTrigger>
        <DropdownMenuContent>
          <DropdownMenuLabel>Periods</DropdownMenuLabel>
          <DropdownMenuRadioGroup aria-label="Periods" value="day">
            <DropdownMenuRadioItem value="day">Day</DropdownMenuRadioItem>
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Period" }));

    // Assert: design.html `menu-label`, a visible eyebrow hidden from
    // screen readers (the group keeps its own name); mono 11px upper case
    // in --subtle-foreground, in Bengali the sans 12/20.
    expect(screen.getByRole("group", { name: "Periods" })).toBeDefined();
    const labelElement = screen.getByText("Periods");
    expect(labelElement.getAttribute("aria-hidden")).toBe("true");
    expect(labelElement.getAttribute("data-slot")).toBe("dropdown-menu-label");
    expect(Array.from(labelElement.classList)).toEqual(
      expect.arrayContaining([
        "font-mono",
        "text-[11px]",
        "leading-4",
        "uppercase",
        "tracking-[0.12em]",
        "text-subtle-foreground",
        "[&:lang(bn)]:font-sans",
        "[&:lang(bn)]:text-[12px]",
        "[&:lang(bn)]:leading-5",
        "[&:lang(bn)]:normal-case",
      ]),
    );
  });

  it("test_keyboard_open_focuses_the_checked_item_not_the_first", async () => {
    // Arrange
    renderPeriodMenuWithWeekChosen();
    const triggerElement = screen.getByRole("button", { name: "Period" });
    triggerElement.focus();

    // Act
    fireEvent.keyDown(triggerElement, { key: "ArrowDown" });

    // Assert: site header spec.md §3, opening moves the focus to the
    // active item (MEMORY K-75).
    await waitFor(() => {
      const weekItem = screen.getByRole("menuitemradio", { name: "Week" });
      expect(document.activeElement).toBe(weekItem);
      expect(weekItem.hasAttribute("data-highlighted")).toBe(true);
    });
    const dayItem = screen.getByRole("menuitemradio", { name: "Day" });
    expect(dayItem.hasAttribute("data-highlighted")).toBe(false);
  });

  it("test_mouse_open_focuses_the_checked_item", async () => {
    // Arrange
    renderPeriodMenuWithWeekChosen();

    // Act
    fireEvent.click(screen.getByRole("button", { name: "Period" }), {
      detail: 1,
    });

    // Assert
    await waitFor(() => {
      const weekItem = screen.getByRole("menuitemradio", { name: "Week" });
      expect(document.activeElement).toBe(weekItem);
    });
  });

  it("test_arrow_down_after_mouse_open_goes_to_item_after_checked", async () => {
    // Arrange
    renderPeriodMenuWithWeekChosen();
    fireEvent.click(screen.getByRole("button", { name: "Period" }), {
      detail: 1,
    });
    const weekItem = await screen.findByRole("menuitemradio", { name: "Week" });
    await waitFor(() => {
      expect(document.activeElement).toBe(weekItem);
    });

    // Act
    fireEvent.keyDown(weekItem, { key: "ArrowDown" });

    // Assert: the checked item is also the highlighted one (MEMORY K-75),
    // so the arrow key moves on from it, not from the first item.
    await waitFor(() => {
      expect(document.activeElement).toBe(
        screen.getByRole("menuitemradio", { name: "Month" }),
      );
    });
  });

  it("test_click_outside_open_menu_gives_focus_back_to_trigger", async () => {
    // Arrange
    renderOpenPeriodMenu();
    const trigger = screen.getByRole("button", { name: "Period" });
    expect(screen.getByRole("menu")).toBeDefined();

    // Act: a whole click on the empty page outside the menu.
    fireEvent.pointerDown(document.body);
    fireEvent.mouseDown(document.body);
    fireEvent.pointerUp(document.body);
    fireEvent.mouseUp(document.body);
    fireEvent.click(document.body);

    // Assert: spec.md §3.6 item 1, the menu closes and the focus is back
    // on the trigger.
    await waitFor(() => {
      expect(document.activeElement).toBe(trigger);
    });
  });

  it("test_outside_press_focuses_trigger_after_pointerup_on_empty_area", async () => {
    // Arrange
    render(<button type="button">Period</button>);
    const trigger = screen.getByRole("button", { name: "Period" });
    expect(document.activeElement).toBe(document.body);

    // Act: the menu closed on the press; the press ends on the empty page.
    focusTriggerAfterOutsidePress(trigger, new Event("pointerdown"));
    expect(document.activeElement).toBe(document.body);
    fireEvent.pointerUp(window);
    await Promise.resolve();

    // Assert
    expect(document.activeElement).toBe(trigger);
  });

  it("test_outside_press_leaves_focus_on_a_control_the_click_focused", async () => {
    // Arrange: the click outside focused an input.
    render(
      <>
        <button type="button">Period</button>
        <input aria-label="City" />
      </>,
    );
    const cityInput = screen.getByLabelText("City");
    cityInput.focus();

    // Act: the menu closed on the click itself.
    focusTriggerAfterOutsidePress(
      screen.getByRole("button", { name: "Period" }),
      new Event("click"),
    );
    await Promise.resolve();

    // Assert: P13, the control that the click focused keeps the focus.
    expect(document.activeElement).toBe(cityInput);
  });

  it("test_outside_press_by_mousedown_focuses_trigger_after_mouseup", async () => {
    // Arrange
    render(<button type="button">Period</button>);
    const trigger = screen.getByRole("button", { name: "Period" });

    // Act: a tap; the browser sends mousedown after pointerup, and the
    // menu closed on that mousedown.
    focusTriggerAfterOutsidePress(trigger, new Event("mousedown"));
    expect(document.activeElement).toBe(document.body);
    fireEvent.mouseUp(window);
    await Promise.resolve();

    // Assert
    expect(document.activeElement).toBe(trigger);
  });

  it("test_outside_press_by_mousedown_ignores_an_earlier_pointerup", async () => {
    // Arrange: the pointerup of the tap came before its mousedown.
    render(<button type="button">Period</button>);
    const trigger = screen.getByRole("button", { name: "Period" });
    fireEvent.pointerUp(window);

    // Act
    focusTriggerAfterOutsidePress(trigger, new Event("mousedown"));
    fireEvent.mouseUp(window);
    await Promise.resolve();

    // Assert
    expect(document.activeElement).toBe(trigger);
  });

  it("test_outside_press_by_pointerdown_waits_for_pointerup_not_mouseup", async () => {
    // Arrange
    render(<button type="button">Period</button>);
    const trigger = screen.getByRole("button", { name: "Period" });

    // Act: the menu closed on the pointerdown of a mouse press.
    focusTriggerAfterOutsidePress(trigger, new Event("pointerdown"));
    fireEvent.mouseUp(window);
    await Promise.resolve();

    // Assert: a mouseup does not end that press; its pointerup does.
    expect(document.activeElement).toBe(document.body);
    fireEvent.pointerUp(window);
    await Promise.resolve();
    expect(document.activeElement).toBe(trigger);
  });

  for (const closeEventName of ["mousedown", "pointerdown"]) {
    const pressEndEventName =
      closeEventName === "mousedown" ? "mouseup" : "pointerup";

    it(`test_outside_press_by_${closeEventName}_keeps_focus_on_a_focused_control`, async () => {
      // Arrange: the press outside focused an input.
      render(
        <>
          <button type="button">Period</button>
          <input aria-label="City" />
        </>,
      );
      const cityInput = screen.getByLabelText("City");
      cityInput.focus();

      // Act
      focusTriggerAfterOutsidePress(
        screen.getByRole("button", { name: "Period" }),
        new Event(closeEventName),
      );
      window.dispatchEvent(new Event(pressEndEventName));
      await Promise.resolve();

      // Assert
      expect(document.activeElement).toBe(cityInput);
    });
  }

  it("test_outside_press_leaves_no_listener_for_a_later_press", async () => {
    // Arrange: a tap closed the menu and gave the focus to the trigger.
    render(<button type="button">Period</button>);
    const trigger = screen.getByRole("button", { name: "Period" });
    focusTriggerAfterOutsidePress(trigger, new Event("mousedown"));
    fireEvent.mouseUp(window);
    await Promise.resolve();
    expect(document.activeElement).toBe(trigger);
    trigger.blur();

    // Act: a later press on the empty page, with the menu closed.
    fireEvent.pointerUp(window);
    fireEvent.mouseUp(window);
    await Promise.resolve();

    // Assert: nothing gives the focus to the trigger again.
    expect(document.activeElement).toBe(document.body);
  });
});

/**
 * Render a closed menu with the items "Day", "Week" (chosen) and
 * "Month", so the chosen item is neither the first nor the last one.
 */
function renderPeriodMenuWithWeekChosen() {
  render(
    <DropdownMenu>
      <DropdownMenuTrigger>Period</DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuRadioGroup value="week">
          <DropdownMenuRadioItem value="day">Day</DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="week">Week</DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="month">Month</DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>,
  );
}
