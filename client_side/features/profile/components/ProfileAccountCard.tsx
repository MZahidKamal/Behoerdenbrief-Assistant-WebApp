"use client";

/**
 * The account card of the profile page (SCREENS S-13): the customer
 * number, shown only here and never on a letter (PRD A-05), and the login
 * email, which cannot be changed (API_DESIGN §4.3).
 */
import { useTranslations } from "next-intl";

import { Card, CardContent } from "@/components/ui/card";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";

/**
 * The account card. It shows nothing while the own account is not known;
 * under UserRouteGuard it is always known.
 *
 * @returns The card with the customer number and the email.
 */
export function ProfileAccountCard() {
  const translateProfile = useTranslations("profile");
  const ownAccountQuery = useOwnAccount();

  const ownAccount = ownAccountQuery.data;
  if (ownAccount === undefined) {
    return null;
  }

  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <h2 className="text-h2 text-foreground">
          {translateProfile("accountTitle")}
        </h2>
        <dl className="flex flex-col gap-3">
          <div>
            <dt className="text-small text-muted-foreground">
              {translateProfile("customerNumberLabel")}
            </dt>
            <dd className="text-body text-foreground">
              {ownAccount.customer_number}
            </dd>
            <dd className="text-small text-muted-foreground">
              {translateProfile("customerNumberHint")}
            </dd>
          </div>
          <div>
            <dt className="text-small text-muted-foreground">
              {translateProfile("emailLabel")}
            </dt>
            <dd className="text-body text-foreground">{ownAccount.email}</dd>
            <dd className="text-small text-muted-foreground">
              {translateProfile("emailHint")}
            </dd>
          </div>
        </dl>
      </CardContent>
    </Card>
  );
}
