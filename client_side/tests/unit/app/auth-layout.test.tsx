/**
 * Component tests for the auth layout. Each auth page renders its own
 * AuthFrame (MEMORY D-237), so the layout passes the page through.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import AuthLayout from "@/app/(auth)/layout";
import englishMessages from "@/messages/en.json";

describe("AuthLayout", () => {
  it("test_auth_layout_shows_page_without_frame", () => {
    // Act
    render(
      <AuthLayout>
        <p>Form column content</p>
      </AuthLayout>,
    );

    // Assert
    expect(screen.getByText("Form column content")).toBeDefined();
    expect(screen.queryByText(englishMessages.authLayout.pointBengaliHelp)).toBeNull();
  });
});
