"use client";

/**
 * The upload page after the letter has arrived (SCREENS S-10): its number
 * and a button for the next letter. T-241 replaces this part with the way to
 * the letter page S-12.
 */
import { CircleCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

/** Props of {@link LetterArrivedCard}. */
export type LetterArrivedCardProps = {
  /** The number that the user sees at the letter. */
  transactionNumber: string;
  /** Called to begin the next letter. */
  onStartNextLetter: () => void;
};

/**
 * The success message. It takes the focus, because the send button is gone;
 * so a screen reader reads it.
 *
 * @param props - See {@link LetterArrivedCardProps}.
 * @returns The card element.
 */
export function LetterArrivedCard({
  transactionNumber,
  onStartNextLetter,
}: LetterArrivedCardProps) {
  const translateUpload = useTranslations("letterUpload");
  const titleRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    titleRef.current?.focus();
  }, []);

  return (
    <section aria-labelledby="letter-arrived-title" className="min-w-0">
      <Card variant="glass">
        <CardContent className="flex flex-col items-start gap-5">
          <CircleCheck aria-hidden="true" className="size-8 text-success" />
          <h2
            id="letter-arrived-title"
            ref={titleRef}
            tabIndex={-1}
            aria-describedby="letter-arrived-number"
            className="text-h2 wrap-break-word text-foreground"
          >
            {translateUpload("arrivedTitle")}
          </h2>
          <p
            id="letter-arrived-number"
            className="text-body wrap-anywhere text-foreground"
          >
            {translateUpload("arrivedNumberText", {
              number: transactionNumber,
            })}
          </p>
          <Button type="button" variant="secondary" onClick={onStartNextLetter}>
            {translateUpload("nextLetterButton")}
          </Button>
        </CardContent>
      </Card>
    </section>
  );
}
