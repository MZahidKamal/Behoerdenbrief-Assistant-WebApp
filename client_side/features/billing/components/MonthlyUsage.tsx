"use client";

/**
 * The letters used this month (PRD B-02; SCREENS S-09, S-15; API_DESIGN
 * §4.8): one limit for all letters with a bar, or one limit per authority.
 * The home page and the subscription page show the same numbers.
 */
import { useTranslations } from "next-intl";
import { useId } from "react";

import { ProgressBar } from "@/components/ui/ProgressBar";
import { getUsageNumbers } from "@/features/billing/subscription-display";
import type { Usage } from "@/features/billing/subscription-types";
import { formatIsoDateAsGermanDate } from "@/lib/german-date";

/** Props of {@link MonthlyUsage}. */
export type MonthlyUsageProps = {
  /** The usage of the API. */
  usage: Usage;
  /** True to list each authority when the limit counts per authority. */
  hasAuthorityList: boolean;
};

/**
 * The used, allowed and remaining letters, and the day they start again.
 *
 * @param props - See {@link MonthlyUsageProps}.
 * @returns The texts, with a bar or with a list of authorities.
 */
export function MonthlyUsage({ usage, hasAuthorityList }: MonthlyUsageProps) {
  const translateSubscription = useTranslations("subscription");
  const usageTextId = useId();
  const { used, limit, remaining, filledPercent } = getUsageNumbers(
    usage.used_this_month,
    usage.transaction_limit,
  );
  const authorityUsages = usage.per_authority ?? [];

  // The numbers go in as text, so the Bengali page keeps Latin digits.
  return (
    <div className="flex flex-col gap-3 text-body text-foreground">
      {usage.limit_scope === "per_authority" ? (
        <>
          <p>
            {translateSubscription("usedThisMonthText", { used: String(used) })}
          </p>
          <p>
            {translateSubscription("limitPerAuthorityText", {
              limit: String(limit),
            })}
          </p>
          {hasAuthorityList && authorityUsages.length === 0 && (
            <p>{translateSubscription("noAuthorityUsageText")}</p>
          )}
          {hasAuthorityList && authorityUsages.length > 0 && (
            <ul
              aria-label={translateSubscription("authorityListLabel")}
              className="flex flex-col"
            >
              {authorityUsages.map((authorityUsage) => (
                <li
                  key={authorityUsage.authority_id}
                  className="flex flex-col gap-1 border-t border-border py-3"
                >
                  {/* The name of a German authority. */}
                  <span lang="de" className="font-medium wrap-anywhere">
                    {authorityUsage.display_name}
                  </span>
                  <span className="text-muted-foreground">
                    {translateSubscription("authorityUsageText", {
                      used: String(authorityUsage.used_this_month),
                      remaining: String(
                        Math.max(0, authorityUsage.remaining_this_month),
                      ),
                    })}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      ) : (
        <>
          <p id={usageTextId}>
            {translateSubscription("usageText", {
              used: String(used),
              limit: String(limit),
            })}
          </p>
          <ProgressBar filledPercent={filledPercent} labelId={usageTextId} />
          <p>
            {translateSubscription("remainingText", {
              remaining: String(remaining),
            })}
          </p>
        </>
      )}
      <p className="text-muted-foreground">
        {translateSubscription("resetText", {
          date: formatIsoDateAsGermanDate(usage.resets_on),
        })}
      </p>
    </div>
  );
}
