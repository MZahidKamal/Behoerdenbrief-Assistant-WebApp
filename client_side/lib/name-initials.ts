/**
 * The initials of a person for the avatar of the page head (S-13 v2.3
 * spec.md §2 "Avatar").
 */

// Splits a text into the characters a person sees: a Bengali conjunct with
// its vowel sign, or a letter with its accent, is one of them.
const visibleCharacterSegmenter = new Intl.Segmenter(undefined, {
  granularity: "grapheme",
});

// A letter, number, punctuation mark or symbol; not a space and not an
// invisible sign such as the zero width space.
const visibleSignPattern = /[\p{L}\p{N}\p{P}\p{S}]/u;

/**
 * Give the first visible character of a name.
 *
 * @param name - The name as the user typed it.
 * @returns The character, or an empty text when the name has none.
 */
function getFirstVisibleCharacter(name: string): string {
  for (const { segment } of visibleCharacterSegmenter.segment(name)) {
    if (visibleSignPattern.test(segment)) {
      return segment;
    }
  }
  return "";
}

/**
 * Give the initials of a person: the first visible character of the first
 * and of the last name.
 *
 * @param firstName - The first name.
 * @param lastName - The last name.
 * @returns The initials, for example "RU".
 */
export function getNameInitials(firstName: string, lastName: string): string {
  return getFirstVisibleCharacter(firstName) + getFirstVisibleCharacter(lastName);
}
