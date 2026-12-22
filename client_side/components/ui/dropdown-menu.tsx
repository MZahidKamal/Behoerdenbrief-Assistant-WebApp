"use client";

import { Menu as MenuPrimitive } from "@base-ui/react/menu";
import * as React from "react";
import { cn } from "@/lib/class-name-merge";
import { CheckIcon } from "lucide-react";

// The checked item of a menu; Base UI sets aria-checked.
const checkedItemSelector = '[role="menuitemradio"][aria-checked="true"]';

// The close reasons of Base UI after which the focus goes back to the
// trigger at once (Design System v2.2 spec.md §3.6 item 1): Escape and a
// choice. A click outside is handled by focusTriggerAfterOutsidePress.
// When the focus leaves the menu (Tab), it stays where the user moved it.
const focusAtOnceCloseReasons = new Set<string>(["escape-key", "item-press"]);

/**
 * After a click outside closed the menu, give the focus to the trigger,
 * unless the click focused a control itself (for example an input), which
 * then keeps it. The browser finishes the click first and nothing stops
 * its default action, so text selection and clicks work as usual. When
 * the menu closed on the press, the check waits for the end of that press:
 * the next pointerup after a pointerdown, the next mouseup after a
 * mousedown. On touch the browser sends mousedown only after pointerup,
 * so after a tap the next pointerup would come only with the next press
 * (TASKS T-453). Either way the check runs in a microtask after the end.
 *
 * @param triggerElement - The trigger of the closed menu.
 * @param closeEvent - The event that closed the menu.
 */
export function focusTriggerAfterOutsidePress(
  triggerElement: HTMLElement | null,
  closeEvent: Event,
): void {
  const focusTriggerWhenNothingHasFocus = () => {
    const focusedElement = document.activeElement;
    if (focusedElement === null || focusedElement === document.body) {
      triggerElement?.focus({ preventScroll: true });
    }
  };
  const pressEndEventName =
    closeEvent.type === "pointerdown"
      ? "pointerup"
      : closeEvent.type === "mousedown"
        ? "mouseup"
        : null;
  if (pressEndEventName !== null) {
    window.addEventListener(
      pressEndEventName,
      () => {
        queueMicrotask(focusTriggerWhenNothingHasFocus);
      },
      { once: true },
    );
    return;
  }
  queueMicrotask(focusTriggerWhenNothingHasFocus);
}

// Given by DropdownMenu to its parts: the refs of the menu popup and of
// the trigger, and whether the menu is open.
const DropdownMenuStateContext = React.createContext<{
  popupElementRef: React.RefObject<HTMLDivElement | null>;
  triggerElementRef: React.RefObject<HTMLButtonElement | null>;
  isOpen: boolean;
}>({
  popupElementRef: { current: null },
  triggerElementRef: { current: null },
  isOpen: false,
});

/**
 * Renders nothing; it moves the focus to the checked item each time the
 * menu opens (MEMORY K-75). The popup mounts one update after the menu
 * opens, and Base UI turns a focus into the highlight only once its items
 * are registered. So the focus waits for a microtask queued here; a child
 * of the popup queues it before Base UI's focus manager queues its own
 * first focus, which then sees the highlight and leaves the focus alone.
 * The effect also runs when the menu opens again while the popup is still
 * mounted from its close animation. Opening by key, Base UI 1.9.0 also
 * highlights the first item; that highlight is in the DOM for a moment,
 * but no painted frame shows it (tests/e2e-development/
 * menu-focus-frames.spec.ts checks the painted frames).
 *
 * @returns Nothing.
 */
function CheckedItemFocusOnOpen() {
  const { popupElementRef, isOpen } = React.use(DropdownMenuStateContext);
  React.useLayoutEffect(() => {
    if (isOpen) {
      queueMicrotask(() => {
        focusCheckedItem(popupElementRef.current);
      });
    }
  }, [isOpen, popupElementRef]);
  return null;
}

/**
 * Move the focus to the checked item inside a menu, if it has one. Base UI
 * highlights an item from its focus event.
 *
 * @param menuElement - The menu popup that holds the items.
 */
function focusCheckedItem(menuElement: HTMLElement | null): void {
  const checkedItem = menuElement?.querySelector<HTMLElement>(checkedItemSelector);
  checkedItem?.focus({ preventScroll: true });
}

/**
 * Root of a dropdown menu: keeps the open state and connects the
 * trigger with the menu (UI_DESIGN §9.2).
 *
 * @param props - All Base UI menu root props.
 * @returns The menu root.
 */
function DropdownMenu({
  onOpenChange,
  ...props
}: MenuPrimitive.Root.Props) {
  const popupElementRef = React.useRef<HTMLDivElement | null>(null);
  const triggerElementRef = React.useRef<HTMLButtonElement | null>(null);
  const [isOpen, setIsOpen] = React.useState(false);

  // CheckedItemFocusOnOpen in the popup reads the popup ref and the open
  // state; DropdownMenuTrigger gives its element to the trigger ref.
  const menuState = React.useMemo(
    () => ({ popupElementRef, triggerElementRef, isOpen }),
    [isOpen],
  );

  return (
    <DropdownMenuStateContext value={menuState}>
      <MenuPrimitive.Root
        data-slot="dropdown-menu"
        {...props}
        onOpenChange={(nextIsOpen, eventDetails) => {
          // Base UI moves the focus back only after the close animation;
          // the focus goes back to the trigger at once instead (after a
          // click outside, once the click is done), and the popup does not
          // move it again (finalFocus in DropdownMenuContent).
          if (!nextIsOpen && eventDetails.reason === "outside-press") {
            focusTriggerAfterOutsidePress(
              triggerElementRef.current,
              eventDetails.event,
            );
          } else if (
            !nextIsOpen &&
            focusAtOnceCloseReasons.has(eventDetails.reason)
          ) {
            triggerElementRef.current?.focus({ preventScroll: true });
          }
          setIsOpen(nextIsOpen);
          onOpenChange?.(nextIsOpen, eventDetails);
        }}
      />
    </DropdownMenuStateContext>
  );
}

/**
 * The button that opens the menu. It has no look of its own; the caller
 * styles it. Base UI adds aria-haspopup and aria-expanded.
 *
 * @param props - All Base UI menu trigger props except `ref` (the menu
 *   uses its own, to give the focus back when the menu closes).
 * @returns The trigger button.
 */
function DropdownMenuTrigger(props: Omit<MenuPrimitive.Trigger.Props, "ref">) {
  const { triggerElementRef } = React.use(DropdownMenuStateContext);
  return (
    <MenuPrimitive.Trigger
      data-slot="dropdown-menu-trigger"
      {...props}
      ref={triggerElementRef}
    />
  );
}

/**
 * Props of {@link DropdownMenuContent}: all Base UI popup props except
 * `ref` (the menu uses its own) and the position of the menu next to its
 * trigger.
 */
export type DropdownMenuContentProps = Omit<MenuPrimitive.Popup.Props, "ref"> &
  Pick<
    MenuPrimitive.Positioner.Props,
    "align" | "alignOffset" | "side" | "sideOffset"
  >;

/**
 * The floating menu card with the items.
 *
 * @param props - See {@link DropdownMenuContentProps}.
 * @returns The menu in a portal.
 */
function DropdownMenuContent({
  align = "start",
  alignOffset = 0,
  side = "bottom",
  sideOffset = 4,
  className,
  children,
  ...props
}: DropdownMenuContentProps) {
  const { popupElementRef } = React.use(DropdownMenuStateContext);
  // The portal puts the menu at the end of <body>, so no parent can cut
  // it off. z-50 is the shadcn/ui overlay layer, above the top bar
  // (z-20, UI_DESIGN §6).
  return (
    <MenuPrimitive.Portal>
      <MenuPrimitive.Positioner
        className="isolate z-50"
        align={align}
        alignOffset={alignOffset}
        side={side}
        sideOffset={sideOffset}
      >
        <MenuPrimitive.Popup
          data-slot="dropdown-menu-content"
          className={cn(
            // Site-header v2.1 `menu-surface`: the --popover surface
            // (MEMORY D-305 Q3), 10px corners, a 1px inner --border-strong
            // ring with the menu shadow. At least as wide as the trigger
            // and at least 220px; it scrolls when the screen is too low.
            "z-50 max-h-(--available-height) w-(--anchor-width) min-w-55",
            "origin-(--transform-origin) overflow-x-hidden overflow-y-auto",
            "rounded-input bg-popover p-1.5 text-popover-foreground",
            "shadow-[inset_0_0_0_1px_var(--border-strong),var(--theme-shadow-menu)]",
            // design.html `animate-menu-in`: a fade and half the motion
            // distance down in 150ms. Design System v2.2 `menu-out`: it
            // closes in 150ms with --ease-exit, opacity 1 → 0 and 4px up,
            // then Base UI removes it. None with "reduce motion"
            // (UI_DESIGN §13).
            "transition-[opacity,translate] duration-(--duration-fast) ease-enter",
            "data-starting-style:opacity-0",
            "data-starting-style:translate-y-[calc(var(--motion-distance)*-0.5)]",
            "data-ending-style:opacity-0 data-ending-style:ease-exit",
            "data-ending-style:translate-y-[calc(var(--motion-distance)*-0.5)]",
            "motion-reduce:transition-none",
            className,
          )}
          {...props}
          // DropdownMenu gives the focus back to the trigger at once.
          finalFocus={false}
          ref={popupElementRef}
        >
          <CheckedItemFocusOnOpen />
          {children}
        </MenuPrimitive.Popup>
      </MenuPrimitive.Positioner>
    </MenuPrimitive.Portal>
  );
}

/**
 * A group of menu items where exactly one is chosen, like radio
 * buttons. `value` is the chosen item; `onValueChange` reports a new one.
 *
 * @param props - All Base UI menu radio group props.
 * @returns The radio group.
 */
function DropdownMenuRadioGroup(props: MenuPrimitive.RadioGroup.Props) {
  return (
    <MenuPrimitive.RadioGroup data-slot="dropdown-menu-radio-group" {...props} />
  );
}

/**
 * One choice inside a {@link DropdownMenuRadioGroup}, with a check mark
 * when it is chosen. The text comes from the caller (message files,
 * RULES §5).
 *
 * @param props - All Base UI menu radio item props.
 * @returns The menu item.
 */
function DropdownMenuRadioItem({
  className,
  children,
  ...props
}: MenuPrimitive.RadioItem.Props) {
  return (
    <MenuPrimitive.RadioItem
      data-slot="dropdown-menu-radio-item"
      className={cn(
        // Site header design.html: 36px (44px on touch), 8px corners,
        // 14px text at 400 (Bengali keeps its 23px line from text-body).
        // The chosen item is --primary at 16 %, also while highlighted;
        // another highlighted item (mouse or arrow keys) gets --accent.
        // There is no "outline-hidden", so the global focus ring stays
        // visible (UI_DESIGN §12), 2px inside the item.
        "relative mb-0.5 flex min-h-9 cursor-default items-center gap-2.5",
        "rounded-menu-item px-2.5 py-1.5 pr-[35px] text-body font-normal",
        "select-none last:mb-0 pointer-coarse:min-h-11",
        "focus-visible:-outline-offset-2 data-checked:bg-primary/16",
        "data-highlighted:not-data-checked:bg-accent",
        "data-disabled:pointer-events-none data-disabled:text-disabled-foreground",
        "[&_svg]:pointer-events-none [&_svg]:shrink-0",
        "[&_svg:not([class*='size-'])]:size-[15px]",
        className,
      )}
      {...props}
    >
      {/* The 15px check mark in --accent-text shows the chosen item.
          Screen readers get the state from aria-checked, so the icon is
          hidden from them. */}
      <span
        className={cn(
          "pointer-events-none absolute right-2.5 flex items-center",
          "justify-center text-accent-text",
        )}
        data-slot="dropdown-menu-radio-item-indicator"
      >
        <MenuPrimitive.RadioItemIndicator>
          <CheckIcon aria-hidden="true" />
        </MenuPrimitive.RadioItemIndicator>
      </span>
      {children}
    </MenuPrimitive.RadioItem>
  );
}

/**
 * The small label above the items (site header design.html
 * `menu-label`): mono 11px upper case in --subtle-foreground; in Bengali
 * the sans font at 12px with a 20px line, without upper case. It only
 * repeats the group's name, so screen readers skip it; the group keeps
 * its own aria-label.
 *
 * @param props - All div props; the text comes from the caller.
 * @returns The label.
 */
function DropdownMenuLabel({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dropdown-menu-label"
      aria-hidden="true"
      className={cn(
        "px-2.5 py-1.5 font-mono text-[11px] leading-4 font-normal",
        "tracking-[0.12em] text-subtle-foreground uppercase",
        "[&:lang(bn)]:font-sans [&:lang(bn)]:text-[12px]",
        "[&:lang(bn)]:leading-5 [&:lang(bn)]:tracking-normal",
        "[&:lang(bn)]:normal-case",
        className,
      )}
      {...props}
    />
  );
}

export {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
};
