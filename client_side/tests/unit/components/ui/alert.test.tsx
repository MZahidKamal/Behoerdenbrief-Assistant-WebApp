/**
 * Component tests for the shared Alert.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

describe("Alert", () => {
  it("test_render_alert_uses_alert_role_when_variant_is_error", () => {
    // Act
    render(
      <Alert variant="error">
        <AlertTitle>Upload failed</AlertTitle>
        <AlertDescription>Please try again.</AlertDescription>
      </Alert>,
    );

    // Assert
    const alertElement = screen.getByRole("alert");
    expect(alertElement.getAttribute("data-variant")).toBe("error");
    expect(alertElement.textContent).toContain("Upload failed");
  });

  it("test_render_alert_has_no_alert_role_when_variant_is_default_info", () => {
    // Act
    const { container } = render(
      <Alert>
        <AlertTitle>Note</AlertTitle>
      </Alert>,
    );

    // Assert
    expect(screen.queryByRole("alert")).toBeNull();
    const alertElement = container.querySelector("[data-slot='alert']");
    expect(alertElement?.getAttribute("data-variant")).toBe("info");
  });

  it("test_render_alert_hides_icon_from_screen_readers_when_rendered", () => {
    // Act
    const { container } = render(
      <Alert variant="success">
        <AlertTitle>Saved</AlertTitle>
      </Alert>,
    );

    // Assert
    const iconElement = container.querySelector("svg");
    expect(iconElement?.getAttribute("aria-hidden")).toBe("true");
  });

  it("test_render_alert_uses_caller_role_when_role_is_given", () => {
    // Act
    render(
      <Alert variant="success" role="status">
        <AlertTitle>Saved</AlertTitle>
      </Alert>,
    );

    // Assert
    expect(screen.getByRole("status")).toBeDefined();
  });
});
