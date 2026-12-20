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

  it("test_render_alert_shows_calendar_clock_when_variant_is_deadline", () => {
    // Act
    const { container } = render(
      <Alert variant="deadline">
        <AlertTitle>Reply by 14.01.2027</AlertTitle>
      </Alert>,
    );

    // Assert: a deadline alert shows the calendar clock (design.html).
    const alertElement = container.querySelector("[data-slot='alert']");
    expect(alertElement?.getAttribute("data-variant")).toBe("deadline");
    const iconElement = container.querySelector("svg");
    expect(iconElement?.getAttribute("class")).toContain("lucide-calendar-clock");
  });

  it.each([
    { variant: "info", colourName: "info" },
    { variant: "success", colourName: "success" },
    { variant: "deadline", colourName: "deadline" },
    { variant: "error", colourName: "destructive" },
  ] as const)(
    "test_render_alert_uses_tinted_fill_and_ring_of_variant_$variant",
    ({ variant, colourName }) => {
      // Act
      const { container } = render(
        <Alert variant={variant}>
          <AlertTitle>Status</AlertTitle>
        </Alert>,
      );

      // Assert: design.html `.alert`, the status colour at 10 % as fill
      // and at 28 % as a 1px inner ring, 10px corners, 12/14px padding,
      // a 16px icon and no border.
      const alertElement = container.querySelector("[data-slot='alert']");
      const alertClassNames = Array.from(alertElement?.classList ?? []);
      expect(alertClassNames).toEqual(
        expect.arrayContaining([
          "rounded-alert",
          "px-3.5",
          "py-3",
          "gap-x-2.5",
          "*:[svg]:size-4",
          `bg-${colourName}/10`,
          `text-${colourName}`,
          `shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--${colourName})_28%,transparent)]`,
        ]),
      );
      expect(alertClassNames).not.toContain("border");
    },
  );

  it("test_render_alert_title_is_13px_medium_in_status_colour", () => {
    // Act
    render(
      <Alert variant="error">
        <AlertTitle>Login failed</AlertTitle>
      </Alert>,
    );

    // Assert: design.html, a 13px title at weight 500 in the status colour
    // of the alert; text-small gives Bengali its 21px line.
    const titleClassNames = Array.from(screen.getByText("Login failed").classList);
    expect(titleClassNames).toEqual(
      expect.arrayContaining(["text-small", "font-medium"]),
    );
    expect(titleClassNames).not.toContain("font-semibold");
    expect(titleClassNames).not.toContain("text-[15px]");
  });

  it("test_render_alert_description_uses_muted_foreground", () => {
    // Act
    render(
      <Alert variant="error">
        <AlertTitle>Login failed</AlertTitle>
        <AlertDescription>Please try again.</AlertDescription>
      </Alert>,
    );

    // Assert: design.html, the text of an alert is in --muted-foreground.
    expect(Array.from(screen.getByText("Please try again.").classList)).toContain(
      "text-muted-foreground",
    );
  });

  it.each([
    { variant: "info", colourName: "info" },
    { variant: "success", colourName: "success" },
    { variant: "deadline", colourName: "deadline" },
    { variant: "error", colourName: "destructive" },
  ] as const)(
    "test_render_alert_bare_link_takes_status_colour_of_$variant",
    ({ variant, colourName }) => {
      // Act
      const { container } = render(
        <Alert variant={variant}>
          <AlertTitle>Status</AlertTitle>
          <AlertDescription>Please try again.</AlertDescription>
        </Alert>,
      );

      // Assert: design.html, a link in an alert is in its status colour;
      // the muted text would make it grey.
      const alertElement = container.querySelector("[data-slot='alert']");
      expect(Array.from(alertElement?.classList ?? [])).toContain(
        `[--alert-status:var(--${colourName})]`,
      );
      expect(
        Array.from(screen.getByText("Please try again.").classList),
      ).toContain("[&_a:not([class])]:text-(--alert-status)");
    },
  );
});
