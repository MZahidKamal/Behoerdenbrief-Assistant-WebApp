/**
 * Hook with the actions that send the new letter (SCREENS S-10). The work is
 * in the store, so it goes on when the user opens another page of the app.
 */
import { useQueryClient } from "@tanstack/react-query";
import { flushSync } from "react-dom";

import { createLetterConnection } from "@/features/letters/letter-connection";
import { letterUploadStore } from "@/features/letters/letter-upload-store";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/** The id of the button that sends the letter. */
export const letterSendButtonId = "letter-send-button";

/** The id of the title above the buttons that add files. */
export const letterAddTitleId = "letter-add-title";

/**
 * Give the actions around the sending. Each one keeps the focus on the page
 * when its own button goes away.
 *
 * @returns The actions.
 */
export function useLetterSending() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();

  function focusElement(elementId: string): void {
    document.getElementById(elementId)?.focus();
  }

  return {
    sendLetter(): void {
      void letterUploadStore.sendLetter(
        createLetterConnection(queryClient, getAccessToken),
      );
    },

    /** The send button is busy then, but it can take the focus. */
    stopSending(): void {
      letterUploadStore.stopSending();
      focusElement(letterSendButtonId);
    },

    checkArrivalAgain(): void {
      flushSync(() => {
        void letterUploadStore.checkArrivalAgain();
      });
      focusElement(letterSendButtonId);
    },

    startNextLetter(): void {
      flushSync(() => {
        letterUploadStore.startNextLetter();
      });
      focusElement(letterAddTitleId);
    },
  };
}
