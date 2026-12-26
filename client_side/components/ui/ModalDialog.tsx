"use client";

import { Dialog as DialogPrimitive } from "@base-ui/react/dialog";
import type { ReactNode, RefObject } from "react";

/** Props of {@link ModalDialog}. */
export type ModalDialogProps = {
  /** The title; it is also the name of the dialog. */
  title: string;
  /** A short text under the title. */
  description: ReactNode;
  /** `alertdialog` for a question that needs an answer (ConfirmDialog). */
  role?: "dialog" | "alertdialog";
  /** The element that takes the focus first; without it, the first one. */
  initialFocusRef?: RefObject<HTMLElement | null>;
  /** Called when the user presses Escape. */
  onClose: () => void;
  /** The content with its own buttons. */
  children: ReactNode;
};

/**
 * A dialog over the page (UI_DESIGN §9.1, §12): it holds the focus and
 * Escape closes it. A click beside it does nothing, so an unfinished change
 * is not lost by accident. The page shows it only while it is open, and
 * moves the focus back to the button that opened it.
 *
 * @param props - See {@link ModalDialogProps}.
 * @returns The open dialog.
 */
export function ModalDialog({
  title,
  description,
  role = "dialog",
  initialFocusRef,
  onClose,
  children,
}: ModalDialogProps) {
  return (
    <DialogPrimitive.Root
      open
      disablePointerDismissal
      onOpenChange={(isOpen) => {
        if (!isOpen) {
          onClose();
        }
      }}
    >
      <DialogPrimitive.Portal>
        <DialogPrimitive.Backdrop className="fixed inset-0 z-50 bg-black/60" />
        {/* In a low window the dialog scrolls here and not the page. */}
        <DialogPrimitive.Viewport className="fixed inset-0 z-50 overflow-y-auto overscroll-contain">
          <div className="flex min-h-full items-center justify-center p-4">
            <DialogPrimitive.Popup
              data-slot="modal-dialog"
              role={role}
              initialFocus={initialFocusRef}
              finalFocus={false}
              className="flex w-full max-w-lg min-w-0 flex-col gap-4 rounded-card border border-border bg-popover p-5 text-popover-foreground shadow-float outline-none"
            >
              <DialogPrimitive.Title className="text-h2 wrap-break-word text-foreground">
                {title}
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="text-body wrap-break-word text-muted-foreground">
                {description}
              </DialogPrimitive.Description>
              {children}
            </DialogPrimitive.Popup>
          </div>
        </DialogPrimitive.Viewport>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
