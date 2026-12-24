/**
 * Component tests for the basic form parts made from native elements
 * (MEMORY D-326): Textarea, NativeSelect, RadioButton and FileInput. They
 * have the look of Input, take a label and keep the props of the element.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fieldLookClassName } from "@/components/ui/field-look";
import { FileInput } from "@/components/ui/file-input";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { RadioButton } from "@/components/ui/radio-button";
import { Textarea } from "@/components/ui/textarea";

describe("basic form parts", () => {
  it.each([
    ["Input", <Input key="field" aria-label="Feld" />],
    ["Textarea", <Textarea key="field" aria-label="Feld" />],
    ["FileInput", <FileInput key="field" aria-label="Feld" />],
  ])("test_%s_has_the_shared_look_of_a_field", (_partName, field) => {
    render(field);
    const classNames = Array.from(screen.getByLabelText("Feld").classList);
    for (const className of [
      "border-input",
      "focus-visible:border-accent-text",
      "aria-invalid:border-destructive",
      "disabled:bg-muted",
    ]) {
      expect(fieldLookClassName.split(" ")).toContain(className);
      expect(classNames).toContain(className);
    }
  });

  it("test_native_select_gives_the_chosen_value_and_hides_its_arrow", () => {
    render(
      <NativeSelect aria-label="Behörde" defaultValue="">
        <option value="">Alle</option>
        <option value="1">Jobcenter</option>
      </NativeSelect>,
    );
    const select = screen.getByLabelText<HTMLSelectElement>("Behörde");
    fireEvent.change(select, { target: { value: "1" } });
    expect(select.value).toBe("1");
    expect(
      select.parentElement?.querySelector("svg")?.getAttribute("aria-hidden"),
    ).toBe("true");
  });

  it("test_radio_buttons_with_one_name_have_one_choice_and_a_label", () => {
    render(
      <fieldset>
        <RadioButton name="art" value="a" defaultChecked>
          Seite
        </RadioButton>
        <RadioButton name="art" value="b">
          Text
        </RadioButton>
      </fieldset>,
    );
    fireEvent.click(screen.getByText("Text"));
    expect(screen.getByLabelText<HTMLInputElement>("Text").checked).toBe(true);
    expect(screen.getByLabelText<HTMLInputElement>("Seite").checked).toBe(false);
  });
});
