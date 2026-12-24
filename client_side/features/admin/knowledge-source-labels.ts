/**
 * The message key of each type and status of a knowledge source, and the
 * Badge variant of each status (SCREENS S-18). The status is always a word;
 * the colour of the badge only repeats it.
 */
import type { BadgeVariant } from "@/components/ui/Badge";
import type {
  IndexingStatus,
  KnowledgeSourceType,
} from "@/features/admin/knowledge-source-types";

/** The message key of each type. */
export const typeMessageKeys = {
  url: "typeUrl",
  text: "typeText",
  pdf: "typePdf",
} as const satisfies Record<KnowledgeSourceType, string>;

/** The message key of each status. */
export const statusMessageKeys = {
  pending: "statusPending",
  processing: "statusProcessing",
  indexed: "statusIndexed",
  failed: "statusFailed",
} as const satisfies Record<IndexingStatus, string>;

/** The Badge variant of each status. */
export const statusBadgeVariants = {
  pending: "neutral",
  processing: "inProgress",
  indexed: "success",
  failed: "destructive",
} as const satisfies Record<IndexingStatus, BadgeVariant>;
