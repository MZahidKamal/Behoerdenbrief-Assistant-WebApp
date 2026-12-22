"use client";

/**
 * The head of the profile page (S-13 v2.3 spec.md §2): the avatar with the
 * initials, the page title, the name and the email of the own account.
 */
import { useTranslations } from "next-intl";

import { PageHead } from "@/components/ui/PageHead";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";

/**
 * The page head with the own name and email. It shows nothing while the
 * own account is not known; under UserRouteGuard it is always known.
 *
 * @returns The page head.
 */
export function ProfilePageHead() {
  const translateProfile = useTranslations("profile");
  const ownAccount = useOwnAccount().data;
  if (ownAccount === undefined) {
    return null;
  }

  return (
    <PageHead
      firstName={ownAccount.first_name}
      lastName={ownAccount.last_name}
      title={translateProfile("title")}
    >
      {/* A long name and a long email wrap inside a word. The "!" keeps
          the serif font in Bengali, where text-h2 brings Geist. */}
      <p className="font-serif! text-h2 wrap-anywhere text-foreground">
        {`${ownAccount.first_name} ${ownAccount.last_name}`}
      </p>
      <p className="text-body break-all text-muted-foreground">
        {ownAccount.email}
      </p>
    </PageHead>
  );
}
