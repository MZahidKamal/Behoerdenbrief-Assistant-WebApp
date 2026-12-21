/**
 * Component tests for the shared field parts: Field, FieldRow and
 * FieldMessages (Design System v2.1 spec.md §3.4 "Field structure",
 * "Field rows").
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  Field,
  FieldMessages,
  FieldRow,
} from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

describe("FieldMessages", () => {
  it("test_field_messages_render_nothing_without_error_or_hint", () => {
    // Act
    const { container } = render(
      <FieldMessages errorId="city-error" hintId="city-hint" />,
    );

    // Assert: no empty block, so no gap under the input.
    expect(container.childElementCount).toBe(0);
  });

  it("test_field_messages_show_the_error_before_the_hint", () => {
    // Act
    render(
      <FieldMessages
        errorId="city-error"
        errorText="Please fill in this field."
        hintId="city-hint"
        hintText="As on your letters"
      />,
    );

    // Assert
    const errorElement = document.getElementById("city-error");
    const hintElement = document.getElementById("city-hint");
    expect(errorElement?.textContent).toBe("Please fill in this field.");
    expect(hintElement?.textContent).toBe("As on your letters");
    expect(errorElement?.nextElementSibling).toBe(hintElement);
  });

  it("test_field_hint_uses_12px_light_subtle_text", () => {
    // Act
    render(<FieldMessages hintId="city-hint" hintText="As on your letters" />);

    // Assert: 12/16 px at weight 300 in --subtle-foreground; Bengali gets
    // its 20px line from the text-caption token (spec.md §3.4).
    const hintClassNames = Array.from(
      screen.getByText("As on your letters").classList,
    );
    expect(hintClassNames).toEqual(
      expect.arrayContaining([
        "text-caption",
        "font-light",
        "text-subtle-foreground",
      ]),
    );
  });

  it("test_field_error_uses_12px_destructive_text_with_a_hidden_icon", () => {
    // Act
    render(
      <FieldMessages errorId="city-error" errorText="Please fill in this field." />,
    );

    // Assert: 12px text in --destructive with a circle-alert icon before
    // it (design.html, field error); the icon is decoration only.
    const errorElement = document.getElementById("city-error");
    expect(Array.from(errorElement?.classList ?? [])).toEqual(
      expect.arrayContaining(["text-caption", "text-destructive"]),
    );
    const iconElement = errorElement?.firstElementChild;
    expect(iconElement?.tagName.toLowerCase()).toBe("svg");
    expect(iconElement?.getAttribute("aria-hidden")).toBe("true");
    expect(Array.from(iconElement?.classList ?? [])).toContain("lucide-circle-alert");
  });
});

describe("Field", () => {
  it("test_field_stacks_label_input_and_messages_6px_apart", () => {
    // Act
    render(
      <Field data-testid="city-field">
        <Label htmlFor="city">City</Label>
        <Input id="city" />
      </Field>,
    );

    // Assert: 6px from label to input to messages (design.html).
    const fieldClassNames = Array.from(
      screen.getByTestId("city-field").classList,
    );
    expect(fieldClassNames).toEqual(
      expect.arrayContaining(["flex", "flex-col", "gap-1.5", "min-w-0"]),
    );
    expect(fieldClassNames).not.toContain("md:grid-rows-subgrid");
  });

  it("test_field_in_a_row_spans_three_subgrid_rows_from_768px", () => {
    // Act
    render(
      <FieldRow data-testid="address-row" className="md:grid-cols-2">
        <Field isInFieldRow data-testid="postal-code-field">
          <Label htmlFor="postal-code">Postal code</Label>
          <Input id="postal-code" />
        </Field>
      </FieldRow>,
    );

    // Assert: label, input and messages are the three rows of the shared
    // row, and the label sits at the bottom of its row (spec.md §3.4
    // "Field rows"); 16px between the fields of a row. From 768px the 6px
    // are top margins and both grids have no row gap, so an empty
    // messages row adds no space (reviewer decision).
    expect(Array.from(screen.getByTestId("address-row").classList)).toEqual(
      expect.arrayContaining(["grid", "gap-4", "md:gap-y-0", "md:grid-cols-2"]),
    );
    expect(
      Array.from(screen.getByTestId("postal-code-field").classList),
    ).toEqual(
      expect.arrayContaining([
        "md:row-span-3",
        "md:grid",
        "md:grid-rows-subgrid",
        "md:gap-y-0",
        "md:[&>*+*]:mt-1.5",
        "md:[&>label]:self-end",
      ]),
    );
  });
});
