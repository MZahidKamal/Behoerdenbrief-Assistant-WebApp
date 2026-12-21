import { Checkbox as CheckboxPrimitive } from "@base-ui/react/checkbox";
import { cn } from "@/lib/class-name-merge";
import { CheckIcon } from "lucide-react";

/**
 * A checkbox with our colours and sizes (UI_DESIGN §9.2), for example
 * for the consents on the register page.
 *
 * It has no text of its own. Give it a visible Label with text from the
 * message files and pass the label's `id` as `aria-labelledby`. Mark an
 * error with `aria-invalid`.
 *
 * @param props - All Base UI checkbox root props.
 * @returns The checkbox element.
 */
function Checkbox({ className, ...props }: CheckboxPrimitive.Root.Props) {
  // The box is 20px; the invisible "after" area around it makes the
  // click and touch area 44px. There is no "outline-none", so the global
  // focus ring stays visible (UI_DESIGN §12). Colours only from tokens.
  // Base UI draws the box as a span, so the disabled look uses its
  // data-disabled attribute (design.html `.cb.dis`: grey box with the
  // --border-strong border, no transparency). The empty box has the
  // --input-background fill (`.cb`); a checked box shows the primary
  // gradient with a --primary border (`.cb.on`). Checked and disabled
  // (Design System v2.2 `.cb.on.dis`, MEMORY K-77): the --muted fill
  // without the gradient, the --border-strong border and the check mark in
  // --disabled-foreground; the two attributes together win over the
  // checked look. The caller colours the label with --disabled-foreground.
  return (
    <CheckboxPrimitive.Root
      data-slot="checkbox"
      className={cn(
        "peer relative flex size-5 shrink-0 items-center justify-center",
        "rounded-checkbox border-[1.5px] border-input bg-input-background",
        "transition-colors duration-(--duration-fast)",
        "motion-reduce:transition-none after:absolute after:-inset-3",
        "data-disabled:cursor-not-allowed",
        "data-disabled:border-border-strong",
        "data-disabled:bg-muted aria-invalid:border-2",
        "aria-invalid:border-destructive data-checked:border-primary",
        "data-checked:bg-primary data-checked:bg-linear-to-b/srgb",
        "data-checked:from-primary-highlight data-checked:to-primary",
        "data-checked:text-primary-foreground",
        "data-checked:data-disabled:bg-none",
        "data-checked:data-disabled:bg-muted",
        "data-checked:data-disabled:border-border-strong",
        "data-checked:data-disabled:text-disabled-foreground",
        className,
      )}
      {...props}
    >
      {/* The check mark is decoration; aria-checked tells the state. */}
      <CheckboxPrimitive.Indicator
        data-slot="checkbox-indicator"
        className={cn(
          "grid place-content-center text-current transition-none",
          "[&>svg]:size-3.5",
        )}
      >
        <CheckIcon aria-hidden="true" />
      </CheckboxPrimitive.Indicator>
    </CheckboxPrimitive.Root>
  );
}

export { Checkbox };
