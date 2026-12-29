"use client";

/**
 * The content of the MCP access tokens page (SCREENS S-23; PRD AD-14): the
 * form for a new token, the dialog that shows it once, and the list with the
 * button that ends a token. A token is never deleted.
 */
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { Badge, type BadgeVariant } from "@/components/ui/Badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import type { McpAccessToken } from "@/features/admin/admin-list-types";
import { AdminListDetail } from "@/features/admin/components/AdminListDetail";
import {
  AdminListFrame,
  getAdminListTitle,
} from "@/features/admin/components/AdminListFrame";
import {
  createMcpTokenButtonId,
  McpTokenForm,
} from "@/features/admin/components/McpTokenForm";
import { NewMcpTokenDialog } from "@/features/admin/components/NewMcpTokenDialog";
import { OpenPageContent } from "@/features/admin/components/OpenPageContent";
import { useMcpAccessTokenList } from "@/features/admin/hooks/useMcpAccessTokenRequests";
import { useMcpTokenRevocation } from "@/features/admin/hooks/useMcpTokenRevocation";
import {
  getMcpAccessTokenState,
  type McpAccessTokenState,
} from "@/features/admin/mcp-access-token-rules";
import { useApiErrorText } from "@/lib/api";
import { getLastFullBerlinDay } from "@/lib/berlin-date";
import {
  formatIsoDateAsGermanDate,
  formatTimeStampAsGermanDateAndTime,
} from "@/lib/german-date";
import { useFormCloseStatus } from "@/lib/useFormCloseStatus";

// The message key and the look of each state.
const stateDisplays = {
  valid: { messageKey: "statusValid", variant: "success" },
  expired: { messageKey: "statusExpired", variant: "neutral" },
  revoked: { messageKey: "statusRevoked", variant: "destructive" },
} as const satisfies Record<
  McpAccessTokenState,
  { messageKey: string; variant: BadgeVariant }
>;

/** Give the id of the button that revokes a token. */
function getRevokeButtonId(tokenId: string): string {
  return `revoke-mcp-token-${tokenId}`;
}

/** The end of a token: a last whole day, a time inside a day, or no end. */
function ExpiryText({ expiresAt }: { expiresAt: string | null }) {
  const translateTokens = useTranslations("adminMcpTokens");
  if (expiresAt === null) {
    return translateTokens("noExpiryText");
  }
  const lastDay = getLastFullBerlinDay(new Date(expiresAt));
  return lastDay === null
    ? formatTimeStampAsGermanDateAndTime(expiresAt)
    : translateTokens("expiryDayText", {
        date: formatIsoDateAsGermanDate(lastDay),
      });
}

/** One token; its partner is the title. */
function McpTokenCard({
  token,
  onRevoke,
}: {
  token: McpAccessToken;
  onRevoke: () => void;
}) {
  const translateTokens = useTranslations("adminMcpTokens");
  const tokenState = getMcpAccessTokenState(token);
  const { messageKey, variant } = stateDisplays[tokenState];
  return (
    <Card>
      <CardContent className="flex min-w-0 flex-col gap-4">
        <h2 className="text-h3 wrap-anywhere text-foreground">
          {token.partner_name}
        </h2>
        <dl className="grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2">
          <AdminListDetail label={translateTokens("statusLabel")}>
            <Badge variant={variant}>{translateTokens(messageKey)}</Badge>
          </AdminListDetail>
          <AdminListDetail label={translateTokens("prefixLabel")}>
            <span translate="no" className="font-mono">
              {token.token_prefix}
            </span>
          </AdminListDetail>
          <AdminListDetail label={translateTokens("createdLabel")}>
            {formatTimeStampAsGermanDateAndTime(token.created_at)}
          </AdminListDetail>
          <AdminListDetail label={translateTokens("expiryLabel")}>
            <ExpiryText expiresAt={token.expires_at} />
          </AdminListDetail>
          <AdminListDetail label={translateTokens("lastUsedLabel")}>
            {token.last_used_at === null
              ? translateTokens("neverUsedText")
              : formatTimeStampAsGermanDateAndTime(token.last_used_at)}
          </AdminListDetail>
        </dl>
        {tokenState !== "revoked" && (
          <Button
            id={getRevokeButtonId(token.id)}
            type="button"
            variant="outline"
            className="md:self-start"
            aria-label={translateTokens("revokeButtonLabel", {
              name: token.partner_name,
              prefix: token.token_prefix,
            })}
            onClick={onRevoke}
          >
            {translateTokens("revokeButton")}
          </Button>
        )}
      </CardContent>
    </Card>
  );
}

/** The new token with its partner, only while its dialog is open. */
type NewToken = { token: string; partnerName: string };

/** The form, the list and the two dialogs. */
function AdminMcpTokensContent() {
  const translateTokens = useTranslations("adminMcpTokens");
  const getApiErrorText = useApiErrorText();
  const list = useMcpAccessTokenList();
  const [newToken, setNewToken] = useState<NewToken | null>(null);
  const [statusName, setStatusName] = useState("");
  const { closeResult, showCloseResult, clearCloseResult } = useFormCloseStatus<
    "created" | "revoked" | "alreadyRevoked" | "cancelled"
  >();
  const revocation = useMcpTokenRevocation({
    reloadTokens: list.reloadTokens,
    onRevoked: (revokeEnd, token) => {
      setStatusName(token.partner_name);
      // The button of the card is gone now.
      showCloseResult(revokeEnd, getAdminListTitle);
    },
    onCancelled: (token) => {
      showCloseResult("cancelled", () =>
        document.getElementById(getRevokeButtonId(token.id)),
      );
    },
  });

  // The browser can keep a left page in memory and show it again with
  // "Back". The secret must not come back with it.
  useEffect(() => {
    /** Forget the new token. */
    function forgetNewToken() {
      setNewToken(null);
    }
    window.addEventListener("pagehide", forgetNewToken);
    return () => {
      window.removeEventListener("pagehide", forgetNewToken);
    };
  }, []);

  /** Give the line about the last closed dialog. */
  function getStatusText(): string {
    switch (closeResult) {
      case "created":
        return translateTokens("createdText", { name: statusName });
      case "revoked":
        return translateTokens("revokedText", { name: statusName });
      case "alreadyRevoked":
        return translateTokens("alreadyRevokedText", { name: statusName });
      default:
        return "";
    }
  }

  return (
    <>
      <AdminListFrame
        title={translateTokens("title")}
        introText={translateTokens("introText")}
        emptyText={translateTokens("emptyText")}
        list={list}
        renderCards={(tokenPage, isBusy) => (
          <ul
            aria-label={translateTokens("listLabel")}
            aria-busy={isBusy || undefined}
            className="flex flex-col gap-4"
          >
            {tokenPage.items.map((token) => (
              <li key={token.id}>
                <McpTokenCard
                  token={token}
                  onRevoke={() => {
                    clearCloseResult();
                    revocation.ask(token);
                  }}
                />
              </li>
            ))}
          </ul>
        )}
      >
        {/* The empty line takes no room, but it stays on the page: a screen
            reader reads out only the changes of a line that it knows. */}
        <p role="status" className="text-body text-foreground empty:-mb-4">
          {getStatusText()}
        </p>
        <McpTokenForm
          showToken={(token, partnerName) => {
            clearCloseResult();
            setNewToken({ token, partnerName });
          }}
          onListChanged={() => void list.showNewestTokens()}
        />
      </AdminListFrame>

      {newToken !== null && (
        <NewMcpTokenDialog
          token={newToken.token}
          partnerName={newToken.partnerName}
          onClose={() => {
            setStatusName(newToken.partnerName);
            setNewToken(null);
            showCloseResult("created", () =>
              document.getElementById(createMcpTokenButtonId),
            );
          }}
        />
      )}
      {revocation.target !== null && (
        <ConfirmDialog
          title={translateTokens("revokeDialogTitle")}
          description={translateTokens("revokeDialogText", {
            name: revocation.target.partner_name,
            prefix: revocation.target.token_prefix,
          })}
          confirmText={translateTokens("revokeConfirmButton")}
          cancelText={translateTokens("cancelButton")}
          isRunning={revocation.isRunning}
          errorTitle={translateTokens("revokeErrorTitle")}
          errorText={
            revocation.error === null ? null : getApiErrorText(revocation.error)
          }
          onConfirm={() => void revocation.confirm()}
          onCancel={revocation.cancel}
        />
      )}
    </>
  );
}

/**
 * The MCP access tokens page. It shows only after AdminRouteGuard let the
 * admin in.
 *
 * @returns The page content; nothing stays when the admin leaves the page,
 *   so a new token is gone too.
 */
export function AdminMcpTokensView() {
  return (
    <OpenPageContent>
      <AdminMcpTokensContent />
    </OpenPageContent>
  );
}
