/**
 * Helpers for the message key check: both message files must always
 * have the same keys, and no text may be empty (RULES §5).
 */

/** A message file, or one nested group inside it. */
export type MessageTree = { [key: string]: string | MessageTree };

/**
 * Collect every text of a message tree with its dotted key path, for
 * example ["layout.appName", "Behördenbrief Assistant"].
 *
 * @param messageTree - The message file or group to walk through.
 * @param parentKeyPath - The key path of the group, empty at the top.
 * @returns One [key path, text] pair per text.
 */
export function collectMessageTexts(
  messageTree: MessageTree,
  parentKeyPath = "",
): Array<[string, string]> {
  return Object.entries(messageTree).flatMap(([key, value]) => {
    const keyPath = parentKeyPath === "" ? key : `${parentKeyPath}.${key}`;
    // A text ends the path; a group adds its own keys below this path.
    return typeof value === "string"
      ? [[keyPath, value] as [string, string]]
      : collectMessageTexts(value, keyPath);
  });
}

/**
 * Find the key paths that exist in the first tree but not in the
 * second. Called both ways, it finds missing and extra keys.
 *
 * @param firstTree - The tree whose keys must all exist in the second.
 * @param secondTree - The tree that is checked.
 * @returns The missing key paths, empty when nothing is missing.
 */
export function findKeyPathsMissingInSecond(
  firstTree: MessageTree,
  secondTree: MessageTree,
): string[] {
  const secondKeyPaths = new Set(
    collectMessageTexts(secondTree).map(([keyPath]) => keyPath),
  );
  return collectMessageTexts(firstTree)
    .map(([keyPath]) => keyPath)
    .filter((keyPath) => !secondKeyPaths.has(keyPath));
}

/**
 * Find the key paths whose text is empty or only spaces, because an
 * empty text is the same as a missing translation.
 *
 * @param messageTree - The message file to check.
 * @returns The key paths with an empty text.
 */
export function findEmptyMessageKeyPaths(messageTree: MessageTree): string[] {
  return collectMessageTexts(messageTree)
    .filter(([, text]) => text.trim() === "")
    .map(([keyPath]) => keyPath);
}
