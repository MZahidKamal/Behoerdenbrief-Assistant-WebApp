import { Checkbox as CheckboxPrimitive } from "@base-ui/react/checkbox";
import { cn } from "cn";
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
  return (
    <CheckboxPrimitive.Root
      data-slot="checkbox"
      className={cn(
        "peer relative flex size-5 shrink-0 items-center justify-center rounded-[4px] border border-input bg-card transition-colors after:absolute after:-inset-3 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive data-checked:border-primary data-checked:bg-primary data-checked:text-primary-foreground",
        className,
      )}
      {...props}
    >
      {/* The check mark is decoration; aria-checked tells the state. */}
      <CheckboxPrimitive.Indicator
        data-slot="checkbox-indicator"
        className="grid place-content-center text-current transition-none [&>svg]:size-4"
      >
        <CheckIcon aria-hidden="true" />
      </CheckboxPrimitive.Indicator>
    </CheckboxPrimitive.Root>
  );
}

export { Checkbox };
