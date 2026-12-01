"use client";

import { Menu as MenuPrimitive } from "@base-ui/react/menu";
import { cn } from "cn";
import { CheckIcon } from "lucide-react";

/**
 * Root of a dropdown menu: keeps the open state and connects the
 * trigger with the menu (UI_DESIGN §9.2).
 *
 * @param props - All Base UI menu root props.
 * @returns The menu root.
 */
function DropdownMenu(props: MenuPrimitive.Root.Props) {
  return <MenuPrimitive.Root data-slot="dropdown-menu" {...props} />;
}

/**
 * The button that opens the menu. It has no look of its own; the caller
 * styles it. Base UI adds aria-haspopup and aria-expanded.
 *
 * @param props - All Base UI menu trigger props.
 * @returns The trigger button.
 */
function DropdownMenuTrigger(props: MenuPrimitive.Trigger.Props) {
  return (
    <MenuPrimitive.Trigger data-slot="dropdown-menu-trigger" {...props} />
  );
}

/**
 * Props of {@link DropdownMenuContent}: all Base UI popup props and the
 * position of the menu next to its trigger.
 */
export type DropdownMenuContentProps = MenuPrimitive.Popup.Props &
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
  ...props
}: DropdownMenuContentProps) {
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
            // A floating card: soft shadow and our border colour
            // (UI_DESIGN §5). At least as wide as the trigger; it
            // scrolls when the screen is too low.
            "z-50 max-h-(--available-height) w-(--anchor-width) min-w-40 origin-(--transform-origin) overflow-x-hidden overflow-y-auto rounded-xl border border-border bg-popover p-1 text-popover-foreground shadow-md",
            // Short fade and scale when it opens and closes: 200 ms,
            // ease-out in and ease-in out (UI_DESIGN §13).
            "transition-[opacity,scale] duration-200 ease-out data-starting-style:scale-95 data-starting-style:opacity-0 data-ending-style:scale-95 data-ending-style:opacity-0 data-ending-style:ease-in",
            className,
          )}
          {...props}
        />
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
        // There is no "outline-hidden", so the global focus ring stays
        // visible (UI_DESIGN §12). The highlighted item (mouse or arrow
        // keys) gets the accent colour. Mouse: 36px; touch: 44px.
        "relative flex min-h-9 cursor-default items-center gap-2 rounded-lg py-1.5 pr-9 pl-2 text-body select-none pointer-coarse:min-h-11 data-highlighted:bg-accent data-highlighted:text-accent-foreground data-disabled:pointer-events-none data-disabled:text-disabled-foreground [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-5",
        className,
      )}
      {...props}
    >
      {/* The check mark shows the chosen item. Screen readers get the
          state from aria-checked, so the icon is hidden from them. */}
      <span
        className="pointer-events-none absolute right-2 flex items-center justify-center"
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

export {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
};
