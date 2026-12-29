"use client";

/**
 * The dialog that shows a new MCP access token once (SCREENS S-23; SECURITY
 * §10a.2). The token is a secret: it is only in the memory of the open page,
 * and it is gone when the dialog closes.
 */
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldHint } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ModalDialog } from "@/components/ui/ModalDialog";

const tokenFieldId = "new-mcp-token";
const copiedCheckboxId = "new-mcp-token-copied";
const closeHintId = "new-mcp-token-close-hint";

/** The props of {@link NewMcpTokenDialog}. */
type NewMcpTokenDialogProps = {
  /** The full token. */
  token: string;
  partnerName: string;
  /** Called only after the admin said that the token is copied. */
  onClose: () => void;
};

/**
 * Show the new token.
 *
 * @param props - See {@link NewMcpTokenDialogProps}.
 * @returns The open dialog.
 */
export function NewMcpTokenDialog({
  token,
  partnerName,
  onClose,
}: NewMcpTokenDialogProps) {
  const translateTokens = useTranslations("adminMcpTokens");
  const copyButtonRef = useRef<HTMLButtonElement>(null);
  const tokenInputRef = useRef<HTMLInputElement>(null);
  const [copyResult, setCopyResult] = useState<"copied" | "refused" | null>(
    null,
  );
  const [isMarkedAsCopied, setIsMarkedAsCopied] = useState(false);

  /** Close the dialog, but never before the check mark is set. */
  function closeWhenCopied() {
    if (isMarkedAsCopied) {
      onClose();
    }
  }

  /** Copy the token, or select it so that the admin can copy it. */
  async function copyToken(): Promise<void> {
    // An empty text first, so the same result is read out again.
    setCopyResult(null);
    try {
      // A browser without a secure connection has no clipboard at all. That
      // error ends in the same place.
      await navigator.clipboard.writeText(token);
      setCopyResult("copied");
    } catch {
      setCopyResult("refused");
      tokenInputRef.current?.focus();
      tokenInputRef.current?.select();
    }
  }

  return (
    <ModalDialog
      title={translateTokens("tokenDialogTitle")}
      description={translateTokens("tokenDialogText")}
      initialFocusRef={copyButtonRef}
      onClose={closeWhenCopied}
    >
      {copyResult === "refused" && (
        <Alert variant="error">
          <AlertDescription>
            {translateTokens("copyRefusedText")}
          </AlertDescription>
        </Alert>
      )}

      <Field>
        <Label htmlFor={tokenFieldId} className="min-w-0 wrap-anywhere">
          {translateTokens("tokenLabel", { name: partnerName })}
        </Label>
        {/* A translation or a spelling check can send the text of a page to
            another server, so both are off. Without a name the browser does
            not remember the value. */}
        <Input
          ref={tokenInputRef}
          id={tokenFieldId}
          type="text"
          readOnly
          translate="no"
          spellCheck={false}
          autoComplete="off"
          value={token}
          className="font-mono"
        />
      </Field>
      <Button
        ref={copyButtonRef}
        type="button"
        variant="outline"
        className="md:self-start"
        onClick={() => void copyToken()}
      >
        {translateTokens("copyButton")}
      </Button>
      <p role="status" className="text-body text-foreground">
        {copyResult === "copied" ? translateTokens("copiedText") : ""}
      </p>

      <div className="flex min-w-0 items-start gap-3">
        <Checkbox
          id={copiedCheckboxId}
          nativeButton
          render={<button type="button" />}
          checked={isMarkedAsCopied}
          onCheckedChange={(isChecked) => {
            setIsMarkedAsCopied(isChecked);
          }}
          className="mt-px"
          aria-labelledby={`${copiedCheckboxId}-label`}
        />
        <Label
          id={`${copiedCheckboxId}-label`}
          htmlFor={copiedCheckboxId}
          className="text-small font-normal text-foreground"
        >
          {translateTokens("copiedCheckboxLabel")}
        </Label>
      </div>

      <FieldHint id={closeHintId}>{translateTokens("closeHint")}</FieldHint>
      {/* It takes the focus also while it is off, so a screen reader reads
          out the hint with the reason. */}
      <Button
        type="button"
        disabled={!isMarkedAsCopied}
        focusableWhenDisabled
        aria-describedby={closeHintId}
        className="md:self-end"
        onClick={closeWhenCopied}
      >
        {translateTokens("closeButton")}
      </Button>
    </ModalDialog>
  );
}
