"use client";

/**
 * The admin 2FA page (SCREENS S-16; API_DESIGN §2.2; PRD AD-12): the API
 * answered `403 mfa_required`, so the admin turns on 2FA here with the
 * 2FA settings of the profile page (MEMORY D-292). It uses only Design
 * System v1.1 parts; its own look comes later.
 */
import { useTranslations } from "next-intl";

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
      <TwoFactorSettings titleLevel="h2" onTurnedOn={onTwoFactorTurnedOn} />
    </div>
  );
}
