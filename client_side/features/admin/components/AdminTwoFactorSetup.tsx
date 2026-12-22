"use client";

/**
 * The admin 2FA page (SCREENS S-16; API_DESIGN §2.2; PRD AD-12): the API
 * answered `403 mfa_required`, so the admin turns on 2FA here with the
 * 2FA settings of the profile page (MEMORY D-292), on the glass card of
 * S-16 v1.3. The page head comes later.
 */
import { useTranslations } from "next-intl";

import { Card } from "@/components/ui/card";
import { TwoFactorSettings } from "@/features/profile/components/TwoFactorSettings";

/** Props of the AdminTwoFactorSetup component. */
export type AdminTwoFactorSetupProps = {
  /** Called after a good setup code turned 2FA on. */
  onTwoFactorTurnedOn: () => void;
};

/**
 * Ask the admin to turn on 2FA, with the setup of the profile page.
 *
 * @param props - The component props.
 * @param props.onTwoFactorTurnedOn - Called after 2FA was turned on.
 * @returns The page title, a short text and the 2FA settings.
 */
export function AdminTwoFactorSetup({
  onTwoFactorTurnedOn,
}: AdminTwoFactorSetupProps) {
  const translateAdminRouteGuard = useTranslations("adminRouteGuard");
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <h1 className="text-h1 text-foreground">
          {translateAdminRouteGuard("twoFactorSetupTitle")}
        </h1>
        <p className="text-body text-foreground">
          {translateAdminRouteGuard("twoFactorSetupText")}
        </p>
      </div>
      {/* On a card: the 2FA settings use colours that are not allowed on
          the aurora field (MEMORY D-321). */}
      <Card
        variant="glass"
        className="gap-5 px-(--card-spacing) lg:data-[variant=glass]:[--card-spacing:--spacing(10)]"
      >
        <TwoFactorSettings titleLevel="h2" onTurnedOn={onTwoFactorTurnedOn} />
      </Card>
    </div>
  );
}
