/**
 * Unit tests for the search text of the admin users list (API_DESIGN §5.7):
 * trimmed, 2 to 254 characters, and an empty text shows all accounts.
 */
import { describe, expect, it } from "vitest";

import { readUserSearch } from "@/features/admin/user-search";

describe("readUserSearch", () => {
  it.each(["", "   "])("test_read_search_'%s'_shows_all_accounts", (text) => {
    expect(readUserSearch(text)).toEqual({ isUsable: true, searchText: null });
  });

  it.each([
    ["  C-0001 ", "C-0001"],
    ["ab", "ab"],
    ["a".repeat(254), "a".repeat(254)],
    // An emoji is one character, like on the server.
    ["😀".repeat(254), "😀".repeat(254)],
  ])("test_read_search_accepts_%s", (text, searchText) => {
    expect(readUserSearch(text)).toEqual({ isUsable: true, searchText });
  });

  it.each(["a", " a ", "😀", "a".repeat(255)])(
    "test_read_search_refuses_%s",
    (text) => {
      expect(readUserSearch(text)).toEqual({ isUsable: false });
    },
  );
});
