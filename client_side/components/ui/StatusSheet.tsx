import type { ReactNode } from "react";

import { Card } from "@/components/ui/card";

/** Props of {@link StatusSheet}. */
export type StatusSheetProps = {
  /** The loading text or the alert. */
  children: ReactNode;
};

/**
 * The glass card that shows the state of a whole page after the login, for
 * example the account check (S-08 v1.3 spec.md §2 "Account check"): the
 * full content width, at least 280px high, its content in the middle.
 *
 * @param props - See {@link StatusSheetProps}.
 * @returns The sheet element.
 */
export function StatusSheet({ children }: StatusSheetProps) {
  // Padding 24px, 32px from 768px (both from Card), 40px from 1024px.
  return (
    <Card
      variant="glass"
      className="min-h-70 justify-center px-(--card-spacing) lg:data-[variant=glass]:[--card-spacing:--spacing(10)]"
    >
      {children}
    </Card>
  );
}
