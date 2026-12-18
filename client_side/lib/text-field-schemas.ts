/**
 * Shared Zod rules of plain text fields (API_DESIGN §1.12): the address
 * fields use the same rule. The server
 * checks every field again and stays the final check.
 */
import { z } from "zod";

/**
 * Count the characters of a text like the server: one Unicode code point
 * is one character, so an emoji or a letter outside the BMP counts once.
 *
 * @param text - The text to count.
 * @returns The number of code points.
 */
export function countCharacters(text: string): number {
  return Array.from(text).length;
}

/**
 * Build the rule of one text: trimmed, not empty, and at most the given
 * number of characters. Like the server, a character is one Unicode code
 * point, so an emoji counts once. Each error message is a field error
 * code of the `fieldErrors` texts.
 *
 * @param maximumCharacters - The most characters the text may have.
 * @returns The Zod rule; its output is the trimmed text.
 */
export function createTrimmedTextSchema(maximumCharacters: number) {
  return z
    .string()
    .trim()
    .min(1, "required")
    .refine(
      (trimmedText) => countCharacters(trimmedText) <= maximumCharacters,
      "too_long",
    );
}
