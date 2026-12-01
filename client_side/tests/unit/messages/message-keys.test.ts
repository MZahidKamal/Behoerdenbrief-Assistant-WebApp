/**
 * Key check for the message files: en.json and bn.json must have the
 * same keys in both directions, and no empty text (RULES §5).
 * The helper tests with small fake trees show that the check really
 * finds a missing key, an extra key and an empty text.
 */
import { describe, expect, it } from "vitest";

import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import {
  findEmptyMessageKeyPaths,
  findKeyPathsMissingInSecond,
} from "../support/message-key-paths";

describe("message files", () => {
  it("test_compare_message_files_finds_no_key_missing_in_bengali_when_files_match", () => {
    // Act
    const keyPathsMissingInBengali = findKeyPathsMissingInSecond(
      englishMessages,
      bengaliMessages,
    );

    // Assert
    expect(keyPathsMissingInBengali).toEqual([]);
  });

  it("test_compare_message_files_finds_no_extra_key_in_bengali_when_files_match", () => {
    // Act
    const extraKeyPathsInBengali = findKeyPathsMissingInSecond(
      bengaliMessages,
      englishMessages,
    );

    // Assert
    expect(extraKeyPathsInBengali).toEqual([]);
  });

  it.each([
    ["en", englishMessages],
    ["bn", bengaliMessages],
  ])(
    "test_check_message_file_finds_no_empty_text_when_file_is_%s",
    (_locale, messages) => {
      // Act
      const emptyKeyPaths = findEmptyMessageKeyPaths(messages);

      // Assert
      expect(emptyKeyPaths).toEqual([]);
    },
  );
});

describe("findKeyPathsMissingInSecond", () => {
  it("test_find_key_paths_missing_in_second_returns_key_when_second_tree_lacks_it", () => {
    // Arrange
    const firstTree = { group: { keptKey: "Text", lostKey: "Text" } };
    const secondTree = { group: { keptKey: "Text" } };

    // Act
    const missingKeyPaths = findKeyPathsMissingInSecond(firstTree, secondTree);

    // Assert
    expect(missingKeyPaths).toEqual(["group.lostKey"]);
  });

  it("test_find_key_paths_missing_in_second_returns_extra_key_when_called_the_other_way", () => {
    // Arrange
    const englishLikeTree = { group: { sharedKey: "Text" } };
    const bengaliLikeTree = { group: { sharedKey: "Text", extraKey: "Text" } };

    // Act
    const extraKeyPaths = findKeyPathsMissingInSecond(
      bengaliLikeTree,
      englishLikeTree,
    );

    // Assert
    expect(extraKeyPaths).toEqual(["group.extraKey"]);
  });

  it("test_find_key_paths_missing_in_second_returns_key_when_text_and_group_differ", () => {
    // Arrange
    const firstTree = { title: "Text" };
    const secondTree = { title: { short: "Text" } };

    // Act
    const missingKeyPaths = findKeyPathsMissingInSecond(firstTree, secondTree);

    // Assert
    expect(missingKeyPaths).toEqual(["title"]);
  });
});

describe("findEmptyMessageKeyPaths", () => {
  it("test_find_empty_message_key_paths_returns_keys_when_text_is_empty_or_spaces", () => {
    // Arrange
    const messageTree = {
      emptyText: "",
      group: { spacesOnly: "   ", filledText: "Text" },
    };

    // Act
    const emptyKeyPaths = findEmptyMessageKeyPaths(messageTree);

    // Assert
    expect(emptyKeyPaths).toEqual(["emptyText", "group.spacesOnly"]);
  });
});
