/**
 * Unit tests for the full page load helper (MEMORY D-237). jsdom cannot
 * load a new page, so the test replaces `location` with a fake.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { replaceLocation } from "@/lib/browser-navigation";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("replaceLocation", () => {
  it("test_replace_location_loads_url_and_replaces_history_entry", () => {
    // Arrange
    const fakeLocation = { replace: vi.fn() };
    vi.stubGlobal("location", fakeLocation);

    // Act
    replaceLocation("/login?reason=session_ended");

    // Assert
    expect(fakeLocation.replace).toHaveBeenCalledTimes(1);
    expect(fakeLocation.replace).toHaveBeenCalledWith(
      "/login?reason=session_ended",
    );
  });
});
