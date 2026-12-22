"use client";

/**
 * The account section of the profile page (SCREENS S-13): the customer
 * number, shown only here and never on a letter (PRD A-05), and the login
 * email, which cannot be changed (API_DESIGN §4.3).
 */
import { useTranslations } from "next-intl";

import { ProfileSection } from "@/features/profile/components/ProfileSection";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { cn } from "@/lib/class-name-merge";

// A read-only value in a quiet box, 40px high like an input but not one:
// --foreground at 4 % with a 1px --border ring (S-13 v2.3 design.html
// `value-well`). A long email wraps inside a word.
const readOnlyBoxClassName =
  "flex min-h-10 items-center rounded-input bg-[color-mix(in_srgb,var(--foreground)_4%,transparent)] px-3.5 py-2 text-body wrap-anywhere text-foreground shadow-[inset_0_0_0_1px_var(--border)]";

// The look of a field hint (FieldHint), here for a value without a field.
const hintClassName = "text-caption font-light text-subtle-foreground";

/**
 * The account section. It shows nothing while the own account is not
 * known; under UserRouteGuard it is always known.
 *
 * @returns The section with the customer number and the email.
 */
export function ProfileAccountCard() {
  const translateProfile = useTranslations("profile");
  const ownAccountQuery = useOwnAccount();

  const ownAccount = ownAccountQuery.data;
  if (ownAccount === undefined) {
    return null;
  }

  return (
    <ProfileSection
      titleId="profile-account-title"
      title={translateProfile("accountTitle")}
    >
      <dl className="grid content-start gap-6 md:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-1.5">
          <dt className="text-small text-muted-foreground">
            {translateProfile("customerNumberLabel")}
          </dt>
          <dd className={cn(readOnlyBoxClassName, "font-mono tracking-[0.02em]")}>
            {ownAccount.customer_number}
          </dd>
          <dd className={hintClassName}>
            {translateProfile("customerNumberHint")}
          </dd>
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <dt className="text-small text-muted-foreground">
            {translateProfile("emailLabel")}
          </dt>
          <dd className={readOnlyBoxClassName}>{ownAccount.email}</dd>
          <dd className={hintClassName}>{translateProfile("emailHint")}</dd>
        </div>
      </dl>
    </ProfileSection>
  );
}
