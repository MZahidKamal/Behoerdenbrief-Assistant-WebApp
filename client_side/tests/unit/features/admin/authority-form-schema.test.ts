/**
 * Unit tests for the authority form schema and its request builders
 * (SCREENS S-17; API_DESIGN §1.12, §5.2).
 */
import { describe, expect, it } from "vitest";

import {
  authorityFormSchema,
  buildAuthorityCreateRequest,
  buildAuthorityFormValues,
  getChangedAuthorityFields,
  type AuthorityFormInput,
} from "@/features/admin/authority-form-schema";
import { buildAdminAuthority } from "@/tests/support/admin-authority";

/**
 * Build form values for a test.
 *
 * @param changedValues - Values that differ from a valid default.
 * @returns The form input.
 */
function buildFormInput(
  changedValues: Partial<AuthorityFormInput> = {},
): AuthorityFormInput {
  return {
    displayName: "Techniker Krankenkasse (TK)",
    description: "Gesetzliche Krankenkasse",
    alternativeNames: [{ value: "Die Techniker" }],
    isActive: true,
    ...changedValues,
  };
}

/**
 * Give the place and the code of every issue of a failed check.
 *
 * @param formInput - The values to check.
 * @returns One text `path:code` for each issue; empty when the check passes.
 */
function getIssues(formInput: AuthorityFormInput): string[] {
  const parseResult = authorityFormSchema.safeParse(formInput);
  return parseResult.success
    ? []
    : parseResult.error.issues.map(
        (issue) => `${issue.path.join(".")}:${issue.message}`,
      );
}

describe("authorityFormSchema", () => {
  it("test_schema_trims_every_text_when_values_are_valid", () => {
    // Act
    const parseResult = authorityFormSchema.parse(
      buildFormInput({
        displayName: "  Jobcenter  ",
        description: "  Text  ",
        alternativeNames: [{ value: "  JC  " }],
      }),
    );

    // Assert
    expect(parseResult.displayName).toBe("Jobcenter");
    expect(parseResult.description).toBe("Text");
    expect(parseResult.alternativeNames).toEqual([{ value: "JC" }]);
  });

  it("test_schema_requires_display_name_when_it_is_blank", () => {
    expect(getIssues(buildFormInput({ displayName: "   " }))).toEqual([
      "displayName:required",
    ]);
  });

  it("test_schema_limits_display_name_to_100_characters", () => {
    expect(getIssues(buildFormInput({ displayName: "a".repeat(100) }))).toEqual(
      [],
    );
    expect(getIssues(buildFormInput({ displayName: "a".repeat(101) }))).toEqual(
      ["displayName:too_long"],
    );
  });

  it("test_schema_accepts_empty_description_and_limits_it_to_1000", () => {
    expect(getIssues(buildFormInput({ description: "" }))).toEqual([]);
    expect(getIssues(buildFormInput({ description: "a".repeat(1000) }))).toEqual(
      [],
    );
    expect(getIssues(buildFormInput({ description: "a".repeat(1001) }))).toEqual(
      ["description:too_long"],
    );
  });

  it("test_schema_accepts_no_other_names", () => {
    expect(getIssues(buildFormInput({ alternativeNames: [] }))).toEqual([]);
  });

  it("test_schema_requires_each_other_name_when_it_is_blank", () => {
    expect(
      getIssues(
        buildFormInput({ alternativeNames: [{ value: "TK" }, { value: " " }] }),
      ),
    ).toEqual(["alternativeNames.1.value:required"]);
  });

  it("test_schema_limits_each_other_name_to_100_characters", () => {
    expect(
      getIssues(
        buildFormInput({ alternativeNames: [{ value: "a".repeat(100) }] }),
      ),
    ).toEqual([]);
    expect(
      getIssues(
        buildFormInput({ alternativeNames: [{ value: "a".repeat(101) }] }),
      ),
    ).toEqual(["alternativeNames.0.value:too_long"]);
  });

  it("test_schema_limits_other_names_to_20", () => {
    const twentyNames = Array.from({ length: 20 }, (_, index) => ({
      value: `Name ${index}`,
    }));

    expect(getIssues(buildFormInput({ alternativeNames: twentyNames }))).toEqual(
      [],
    );
    expect(
      getIssues(
        buildFormInput({
          alternativeNames: [...twentyNames, { value: "Name 20" }],
        }),
      ),
    ).toEqual(["alternativeNames:too_long"]);
  });

  it("test_schema_rejects_other_names_that_differ_only_in_case", () => {
    expect(
      getIssues(
        buildFormInput({
          alternativeNames: [{ value: "Die Techniker" }, { value: "DIE techniker" }],
        }),
      ),
    ).toEqual(["alternativeNames:invalid_format"]);
  });

  it("test_schema_accepts_different_other_names", () => {
    expect(
      getIssues(
        buildFormInput({ alternativeNames: [{ value: "TK" }, { value: "T K" }] }),
      ),
    ).toEqual([]);
  });
});

describe("buildAuthorityFormValues", () => {
  it("test_form_values_are_empty_and_inactive_for_a_new_authority", () => {
    expect(buildAuthorityFormValues(null)).toEqual({
      displayName: "",
      description: "",
      alternativeNames: [],
      isActive: false,
    });
  });

  it("test_form_values_come_from_the_saved_authority", () => {
    expect(
      buildAuthorityFormValues(
        buildAdminAuthority({
          description: null,
          alternative_names: ["TK", "Die Techniker"],
          is_active: false,
        }),
      ),
    ).toEqual({
      displayName: "Techniker Krankenkasse (TK)",
      description: "",
      alternativeNames: [{ value: "TK" }, { value: "Die Techniker" }],
      isActive: false,
    });
  });
});

describe("buildAuthorityCreateRequest", () => {
  it("test_create_request_sends_all_four_fields", () => {
    expect(
      buildAuthorityCreateRequest({
        displayName: "Jobcenter",
        description: "Text",
        alternativeNames: [{ value: "JC" }],
        isActive: true,
      }),
    ).toEqual({
      display_name: "Jobcenter",
      description: "Text",
      alternative_names: ["JC"],
      is_active: true,
    });
  });

  it("test_create_request_sends_null_when_description_is_empty", () => {
    expect(
      buildAuthorityCreateRequest({
        displayName: "Jobcenter",
        description: "",
        alternativeNames: [],
        isActive: false,
      }),
    ).toEqual({
      display_name: "Jobcenter",
      description: null,
      alternative_names: [],
      is_active: false,
    });
  });
});

describe("getChangedAuthorityFields", () => {
  const savedAuthority = buildAdminAuthority();
  const unchangedValues = {
    displayName: "Techniker Krankenkasse (TK)",
    description: "Gesetzliche Krankenkasse",
    alternativeNames: [{ value: "Die Techniker" }],
    isActive: true,
  };

  it("test_changed_fields_are_empty_when_nothing_changed", () => {
    expect(getChangedAuthorityFields(unchangedValues, savedAuthority)).toEqual({});
  });

  it("test_changed_fields_hold_only_the_new_display_name", () => {
    expect(
      getChangedAuthorityFields(
        { ...unchangedValues, displayName: "TK" },
        savedAuthority,
      ),
    ).toEqual({ display_name: "TK" });
  });

  it("test_changed_fields_hold_only_the_new_description", () => {
    expect(
      getChangedAuthorityFields(
        { ...unchangedValues, description: "Neu" },
        savedAuthority,
      ),
    ).toEqual({ description: "Neu" });
  });

  it("test_changed_fields_send_null_when_description_is_cleared", () => {
    expect(
      getChangedAuthorityFields(
        { ...unchangedValues, description: "" },
        savedAuthority,
      ),
    ).toEqual({ description: null });
  });

  it("test_changed_fields_ignore_empty_description_when_saved_is_null", () => {
    expect(
      getChangedAuthorityFields(
        { ...unchangedValues, description: "" },
        buildAdminAuthority({ description: null }),
      ),
    ).toEqual({});
  });

  it("test_changed_fields_hold_other_names_when_one_is_added", () => {
    expect(
      getChangedAuthorityFields(
        {
          ...unchangedValues,
          alternativeNames: [{ value: "Die Techniker" }, { value: "TK" }],
        },
        savedAuthority,
      ),
    ).toEqual({ alternative_names: ["Die Techniker", "TK"] });
  });

  it("test_changed_fields_hold_other_names_when_one_is_renamed", () => {
    expect(
      getChangedAuthorityFields(
        { ...unchangedValues, alternativeNames: [{ value: "TK" }] },
        savedAuthority,
      ),
    ).toEqual({ alternative_names: ["TK"] });
  });

  it("test_changed_fields_hold_other_names_when_all_are_removed", () => {
    expect(
      getChangedAuthorityFields(
        { ...unchangedValues, alternativeNames: [] },
        savedAuthority,
      ),
    ).toEqual({ alternative_names: [] });
  });

  it("test_changed_fields_hold_other_names_when_the_order_changes", () => {
    expect(
      getChangedAuthorityFields(
        {
          ...unchangedValues,
          alternativeNames: [{ value: "B" }, { value: "A" }],
        },
        buildAdminAuthority({ alternative_names: ["A", "B"] }),
      ),
    ).toEqual({ alternative_names: ["B", "A"] });
  });

  it("test_changed_fields_hold_only_the_new_active_status", () => {
    expect(
      getChangedAuthorityFields(
        { ...unchangedValues, isActive: false },
        savedAuthority,
      ),
    ).toEqual({ is_active: false });
  });
});
