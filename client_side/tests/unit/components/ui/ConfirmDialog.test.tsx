/**
 * Component tests for the question before an action that cannot be undone
 * (UI_DESIGN §9.3): its role and name, the first focus, the buttons, Escape,
 * and the time while the request runs.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import {
  ConfirmDialog,
  type ConfirmDialogProps,
} from "@/components/ui/ConfirmDialog";

/** Render the open dialog and give the two mocked handlers. */
function renderDialog(changedProps: Partial<ConfirmDialogProps> = {}) {
  const onConfirm = vi.fn();
  const onCancel = vi.fn();
  render(
    <ConfirmDialog
      title="Delete it?"
      description="It is gone forever."
      confirmText="Delete forever"
      cancelText="Cancel"
      isRunning={false}
      errorTitle="It did not work"
      errorText={null}
      onConfirm={onConfirm}
      onCancel={onCancel}
      {...changedProps}
    />,
  );
  return { onConfirm, onCancel };
}

/** Give a button of the dialog. */
const getButton = (name: string) => screen.getByRole("button", { name });

/** Press Escape inside the dialog. */
function pressEscape() {
  fireEvent.keyDown(screen.getByRole("alertdialog"), { key: "Escape" });
}

describe("ConfirmDialog", () => {
  it("test_dialog_has_its_role_name_text_and_the_focus_on_cancel", async () => {
    renderDialog();
    const dialog = screen.getByRole("alertdialog", { name: "Delete it?" });
    const descriptionId = dialog.getAttribute("aria-describedby") ?? "";
    expect(document.getElementById(descriptionId)?.textContent).toBe(
      "It is gone forever.",
    );
    await waitFor(() => {
      expect(document.activeElement).toBe(getButton("Cancel"));
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("test_each_button_calls_only_its_own_handler", () => {
    const { onConfirm, onCancel } = renderDialog();
    fireEvent.click(getButton("Cancel"));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
    fireEvent.click(getButton("Delete forever"));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("test_escape_cancels", () => {
    const { onConfirm, onCancel } = renderDialog();
    pressEscape();
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("test_running_request_blocks_both_buttons_and_escape", () => {
    const { onConfirm, onCancel } = renderDialog({ isRunning: true });
    pressEscape();
    fireEvent.click(getButton("Cancel"));
    fireEvent.click(getButton("Delete forever"));
    expect(onCancel).not.toHaveBeenCalled();
    expect(onConfirm).not.toHaveBeenCalled();
    expect(getButton("Delete forever").getAttribute("aria-busy")).toBe("true");
  });

  it("test_error_shows_as_an_alert_in_the_dialog", () => {
    renderDialog({ errorText: "Please try again." });
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toBe("It did not workPlease try again.");
    expect(screen.getByRole("alertdialog").contains(alert)).toBe(true);
  });
});
