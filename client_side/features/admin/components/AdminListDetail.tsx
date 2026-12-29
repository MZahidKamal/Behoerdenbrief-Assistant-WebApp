"use client";

import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { cn } from "@/lib/class-name-merge";

/** The props of {@link AdminListDetail}. */
type AdminListDetailProps = {
  label: string;
  /** True for a long value that takes the whole width of the card. */
  isWide?: boolean;
  children: ReactNode;
};

/**
 * One label with its value in a card of an admin list.
 *
 * @param props - See {@link AdminListDetailProps}.
 * @returns The pair for a `dl` element.
 */
export function AdminListDetail({
  label,
  isWide = false,
  children,
}: AdminListDetailProps) {
  return (
    <div className={cn("min-w-0", isWide && "md:col-span-2")}>
      <dt className="text-small text-muted-foreground">{label}</dt>
      <dd className="text-body wrap-anywhere text-foreground">{children}</dd>
    </div>
  );
}

/**
 * The sign for a value that does not exist. A screen reader reads a text,
 * because it can leave out a dash.
 *
 * @returns The dash and its hidden text.
 */
export function MissingValue() {
  const translateLists = useTranslations("adminLists");
  return (
    <>
      <span aria-hidden="true">—</span>
      <span className="sr-only">{translateLists("missingValue")}</span>
    </>
  );
}
