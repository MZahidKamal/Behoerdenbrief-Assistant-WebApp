/**
 * The search text of the admin users list (API_DESIGN §5.7). It can be an
 * email address, so it goes only into the request: never into the address of
 * the page, a title, a log or the browser storage (SECURITY §15).
 */
import { countCharacters } from "@/lib/text-field-schemas";

// The limits of the server, after trimming.
const minimumSearchCharacters = 2;
const maximumSearchCharacters = 254;

/** A usable search (null shows all accounts), or a text that is refused. */
export type UserSearchReading =
  | { isUsable: true; searchText: string | null }
  | { isUsable: false };

/**
 * Read the typed search text before a request.
 *
 * @param typedText - The text of the field.
 * @returns The trimmed text, null for an empty one, or a refusal when it is
 *   too short or too long.
 */
export function readUserSearch(typedText: string): UserSearchReading {
  const searchText = typedText.trim();
  if (searchText === "") {
    return { isUsable: true, searchText: null };
  }
  const characterCount = countCharacters(searchText);
  return characterCount < minimumSearchCharacters ||
    characterCount > maximumSearchCharacters
    ? { isUsable: false }
    : { isUsable: true, searchText };
}
