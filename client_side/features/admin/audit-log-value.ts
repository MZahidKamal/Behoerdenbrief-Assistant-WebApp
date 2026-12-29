/**
 * Reads the changed fields of an audit entry (API_DESIGN §5.8): the API gives
 * any JSON value, and the page shows each one as plain text.
 */

/** A value in the form in which the page shows it. */
export type AuditValueDisplay =
  | { kind: "none" | "yes" | "no" | "emptyText" | "emptyList" }
  | { kind: "text"; text: string }
  | { kind: "list"; items: AuditValueDisplay[] };

/** One changed field with its old and its new value. */
export type AuditFieldChange = {
  fieldName: string;
  oldValue: AuditValueDisplay;
  newValue: AuditValueDisplay;
};

/** Check that a value is an object with named fields. */
function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * Turn a JSON value into its display form.
 *
 * @param value - The value of the API.
 * @returns A word for null, true, false and an empty value; a list for a
 *   list; else the value as text, and an object as JSON text.
 */
export function describeAuditValue(value: unknown): AuditValueDisplay {
  if (value === null || value === undefined) {
    return { kind: "none" };
  }
  if (typeof value === "boolean") {
    return { kind: value ? "yes" : "no" };
  }
  if (Array.isArray(value)) {
    return value.length === 0
      ? { kind: "emptyList" }
      : { kind: "list", items: value.map(describeAuditValue) };
  }
  if (isRecord(value)) {
    return { kind: "text", text: JSON.stringify(value, null, 2) };
  }
  const text = String(value);
  return text === "" ? { kind: "emptyText" } : { kind: "text", text };
}

/**
 * Give the changed fields of an entry, in the order of the API.
 *
 * @param changeDetails - The `change_details` of the entry.
 * @returns One item for each field; an empty list without details. A field
 *   without an old and a new value shows its whole value as the new one.
 */
export function readAuditFieldChanges(
  changeDetails: Record<string, unknown> | null,
): AuditFieldChange[] {
  return Object.entries(changeDetails ?? {}).map(([fieldName, change]) => {
    const hasBothValues =
      isRecord(change) &&
      Object.hasOwn(change, "old") &&
      Object.hasOwn(change, "new");
    return {
      fieldName,
      oldValue: describeAuditValue(hasBothValues ? change.old : null),
      newValue: describeAuditValue(hasBothValues ? change.new : change),
    };
  });
}
