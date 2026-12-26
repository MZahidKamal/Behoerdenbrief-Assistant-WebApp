"use client";

import { useRef, type ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ModalDialog } from "@/components/ui/ModalDialog";

/** Props of {@link ConfirmDialog}. */
export type ConfirmDialogProps = {
  /** The question; it is also the name of the dialog. */
  title: string;
  /** What happens, with the name of the thing that is deleted. */
  description: ReactNode;
  /** The text of the button that does it. */
  confirmText: string;
  cancelText: string;
  /** True while the request runs: nothing closes the dialog then. */
  isRunning: boolean;
  /** The title above an error text. */
  errorTitle: string;
  /** Why it did not work, or null. */
  errorText: string | null;
  /** Called when the user presses the button that does it. */
  onConfirm: () => void;
  /** Called for "Cancel" and Escape, never while the request runs. */
  onCancel: () => void;
};

/**
 * The question before an action that cannot be undone (UI_DESIGN §9.3). The
 * focus starts on "Cancel", so Enter alone never deletes anything. A click
 * beside the dialog does nothing. The page shows it only while it is open,
 * and moves the focus on after it closed.
 *
 * @param props - See {@link ConfirmDialogProps}.
 * @returns The open dialog.
 */
export function ConfirmDialog({
  title,
  description,
  confirmText,
  cancelText,
  isRunning,
  errorTitle,
  errorText,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const cancelButtonRef = useRef<HTMLButtonElement>(null);
  return (
    <ModalDialog
      role="alertdialog"
      title={title}
      description={description}
      initialFocusRef={cancelButtonRef}
      onClose={() => {
        if (!isRunning) {
          onCancel();
        }
      }}
    >
      {errorText !== null && (
        <Alert variant="error">
          <AlertTitle>{errorTitle}</AlertTitle>
          <AlertDescription>{errorText}</AlertDescription>
        </Alert>
      )}
      <div className="flex flex-col gap-3 md:flex-row md:justify-end">
        <Button
          ref={cancelButtonRef}
          type="button"
          variant="outline"
          disabled={isRunning}
          onClick={onCancel}
        >
          {cancelText}
        </Button>
        {/* While the request runs it keeps the focus and shows a spinner. It
            still catches the mouse then, or the second click of a double
            click would take the focus away. */}
        <Button
          type="button"
          variant="destructive-filled"
          className="data-disabled:aria-busy:pointer-events-auto"
          isLoading={isRunning}
          onClick={onConfirm}
        >
          {confirmText}
        </Button>
      </div>
    </ModalDialog>
  );
}
