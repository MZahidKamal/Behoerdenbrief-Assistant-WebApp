/**
 * Component tests for the shared Alert.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  Alert,
  AlertAction,
  AlertDescription,
  AlertTitle,
} from "@/components/ui/alert";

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

  it("test_render_alert_shows_focus_ring_when_it_takes_focus", () => {
    // Act: forms give the alert tabIndex -1 and move the focus to it.
    render(
      <Alert variant="error" tabIndex={-1}>
        <AlertTitle>Please fix the following:</AlertTitle>
      </Alert>,
    );

    // Assert: the ring classes apply on :focus, not only :focus-visible,
    // so a mouse user also sees where the focus went (UI_DESIGN §12).
    const alertElement = screen.queryByRole("alert");
    expect(alertElement).not.toBeNull();
    const alertClassNames = (alertElement as HTMLElement).className.split(" ");
    expect(alertClassNames).toContain("focus:outline-2");
    expect(alertClassNames).toContain("focus:outline-offset-2");
    expect(alertClassNames).toContain("focus:outline-ring");
  });

  it("test_render_alert_action_shows_action_in_top_right_corner", () => {
    // Act
    const { container } = render(
      <Alert>
        <AlertTitle>Note</AlertTitle>
        <AlertAction>
          <button type="button">Close</button>
        </AlertAction>
      </Alert>,
    );

    // Assert
    const actionElement = container.querySelector("[data-slot='alert-action']");
    expect(actionElement).not.toBeNull();
    const actionClassNames = (actionElement as HTMLElement).className.split(" ");
    expect(actionClassNames).toContain("absolute");
    expect(actionClassNames).toContain("top-3");
    expect(actionClassNames).toContain("right-3");
    expect(screen.queryByRole("button", { name: "Close" })).not.toBeNull();
  });

  it("test_render_alert_shows_calendar_clock_when_variant_is_warning", () => {
    // Act
    const { container } = render(
      <Alert variant="warning">
        <AlertTitle>Deadline soon</AlertTitle>
      </Alert>,
    );

    // Assert: a warning is about a deadline (design.html).
    const iconElement = container.querySelector("svg");
    expect(iconElement?.getAttribute("class")).toContain("lucide-calendar-clock");
  });

  it("test_render_alert_uses_v1_1_radius_without_border_when_rendered", () => {
    // Act
    const { container } = render(
      <Alert variant="error">
        <AlertTitle>Login failed</AlertTitle>
      </Alert>,
    );

    // Assert: spec.md §5.4, 12px corners; the soft background is enough.
    const alertElement = container.querySelector("[data-slot='alert']");
    const alertClassNames = Array.from(alertElement?.classList ?? []);
    expect(alertClassNames).toContain("rounded-alert");
    expect(alertClassNames).not.toContain("border");
  });
});
