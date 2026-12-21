/**
 * Split a title or a tagline for its accent word (DESIGN_HANDOFF §5
 * "Rules to come"; S-03 v2.1 spec.md §2). The text stays one message key;
 * the page only wraps the accent part in `<em>`, so a screen reader still
 * reads one text.
 */

/** A text split into the part before the accent and the accent part. */
export type AccentTextParts = {
  /** The text before the accent part, with its space or comma. */
  leadText: string;
  /** The accent part, or null when the text has none. */
  accentText: string | null;
};

/**
 * Split a page title at its last space: the last word is the accent word.
 *
 * @param titleText - The title text from the message files.
 * @returns The parts; a title without a space has no accent word.
 */
export function splitTitleAtLastWord(titleText: string): AccentTextParts {
  const lastSpaceIndex = titleText.lastIndexOf(" ");
  if (lastSpaceIndex === -1 || lastSpaceIndex === titleText.length - 1) {
    return { leadText: titleText, accentText: null };
  }
  return {
    leadText: titleText.slice(0, lastSpaceIndex + 1),
    accentText: titleText.slice(lastSpaceIndex + 1),
  };
}

/**
 * Split a text after its last comma: the rest is the accent part, for
 * example "in Bengali." of the auth tagline.
 *
 * @param text - The text from the message files.
 * @returns The parts; the comma and the space after it stay in the lead
 *   part, and a text without a comma has no accent part.
 */
export function splitTextAfterLastComma(text: string): AccentTextParts {
  const lastCommaIndex = text.lastIndexOf(",");
  if (lastCommaIndex === -1) {
    return { leadText: text, accentText: null };
  }
  const accentText = text.slice(lastCommaIndex + 1).trimStart();
  if (accentText === "") {
    return { leadText: text, accentText: null };
  }
  return {
    leadText: text.slice(0, text.length - accentText.length),
    accentText,
  };
}
