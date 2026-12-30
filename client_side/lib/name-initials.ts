/**
 * The initials of a person for the avatar of the page head (S-13 v2.3
 * spec.md §2 "Avatar").
 */

// One character with all that belongs to it: the next letter of a Bengali
// conjunct (after the sign U+09CD), and vowel signs, accents and joiners.
const characterWithSignsPattern =
  /[\s\S](?:\u09cd\u200d?\p{L}|[\p{M}\u200c\u200d])*/gu;

/**
 * Split a text into the characters a person sees: a Bengali conjunct with
 * its vowel sign, or a letter with its accent, is one of them. Firefox has
 * `Intl.Segmenter` only since 125 (MEMORY D-355); the pattern is good enough
 * for a name without it.
 */
function splitIntoVisibleCharacters(text: string): string[] {
  if (typeof Intl.Segmenter !== "function") {
    return text.match(characterWithSignsPattern) ?? [];
  }
  const segmenter = new Intl.Segmenter(undefined, { granularity: "grapheme" });
  return Array.from(segmenter.segment(text), ({ segment }) => segment);
}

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
  return (
    splitIntoVisibleCharacters(name).find((character) =>
      visibleSignPattern.test(character),
    ) ?? ""
  );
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
