/**
 * Unit tests for the values of an audit entry (API_DESIGN §5.8): the API can
 * give any JSON value, and each one gets a readable form.
 */
import { describe, expect, it } from "vitest";

import {
  describeAuditValue,
  readAuditFieldChanges,
} from "@/features/admin/audit-log-value";

describe("describeAuditValue", () => {
  it.each([
    [null, { kind: "none" }],
    [undefined, { kind: "none" }],
    [true, { kind: "yes" }],
    [false, { kind: "no" }],
    [0, { kind: "text", text: "0" }],
    [4.5, { kind: "text", text: "4.5" }],
    ["", { kind: "emptyText" }],
    ["<b>fett</b>", { kind: "text", text: "<b>fett</b>" }],
    [[], { kind: "emptyList" }],
    [
      ["TK", null, ["a"]],
      {
        kind: "list",
        items: [
          { kind: "text", text: "TK" },
          { kind: "none" },
          { kind: "list", items: [{ kind: "text", text: "a" }] },
        ],
      },
    ],
    [{ size: 3 }, { kind: "text", text: '{\n  "size": 3\n}' }],
  ])("test_describe_value_of_%j", (value, expectedDisplay) => {
    expect(describeAuditValue(value)).toEqual(expectedDisplay);
  });
});

describe("readAuditFieldChanges", () => {
  it("test_read_changes_is_empty_without_details", () => {
    expect(readAuditFieldChanges(null)).toEqual([]);
    expect(readAuditFieldChanges({})).toEqual([]);
  });

  it("test_read_changes_keeps_the_order_and_both_values", () => {
    expect(
      readAuditFieldChanges({
        title: { old: "Alt", new: "Neu" },
        is_active: { old: null, new: false },
      }),
    ).toEqual([
      {
        fieldName: "title",
        oldValue: { kind: "text", text: "Alt" },
        newValue: { kind: "text", text: "Neu" },
      },
      {
        fieldName: "is_active",
        oldValue: { kind: "none" },
        newValue: { kind: "no" },
      },
    ]);
  });

  it("test_read_changes_shows_a_field_of_another_form_as_a_whole", () => {
    expect(readAuditFieldChanges({ note: "x", part: { old: 1 } })).toEqual([
      {
        fieldName: "note",
        oldValue: { kind: "none" },
        newValue: { kind: "text", text: "x" },
      },
      {
        fieldName: "part",
        oldValue: { kind: "none" },
        newValue: { kind: "text", text: '{\n  "old": 1\n}' },
      },
    ]);
  });
});
