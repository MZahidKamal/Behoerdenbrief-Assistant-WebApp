/**
 * Give the text of a message as the user sees it: without the rich-text
 * tag that marks German words with `lang="de"` (MEMORY D-319 Q1).
 *
 * @param messageText - A text from messages/en.json or messages/bn.json.
 * @returns The text without the `<german>` tags.
 */
export function removeGermanTags(messageText: string): string {
  return messageText.replaceAll(/<\/?german>/g, "");
}
