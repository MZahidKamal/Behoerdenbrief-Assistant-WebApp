/**
 * Shared test builder for the answer of `GET /api/v1/me` (API_DESIGN §4.3).
 */
import type { OwnAccount } from "@/features/users/login-redirect";

/**
 * Build an own account with invented data.
 *
 * @param accountStatus - The account status; `active` by default.
 * @param isProfileComplete - Whether the profile is complete.
 * @returns The account as `GET /api/v1/me` gives it.
 */
export function buildOwnAccount(
  accountStatus: OwnAccount["account_status"] = "active",
  isProfileComplete = true,
): OwnAccount {
  return {
    id: "6b0d2f9e-1c55-4a8e-9a43-0e2b7a1d5c10",
    customer_number: "C-000123",
    email: "rahim@example.com",
    first_name: "Rahim",
    last_name: "Uddin",
    date_of_birth: "1990-05-14",
    address: null,
    account_status: accountStatus,
    role: "user",
    is_profile_complete: isProfileComplete,
    // The trial starts with the complete profile.
    is_read_only: !isProfileComplete,
    notification_settings: {
      reminder_email_enabled: true,
      reminder_push_enabled: false,
      reminder_days_before_deadline: [7, 3, 1],
    },
    created_at: "2026-11-19T21:43:00Z",
  };
}

/**
 * Build an active own account with a complete profile and an invented
 * address, as the profile page gets it.
 *
 * @returns The account as `GET /api/v1/me` gives it.
 */
export function buildOwnAccountWithAddress(): OwnAccount {
  return {
    ...buildOwnAccount(),
    address: {
      address_line: "Musterstraße 1",
      postal_code: "60311",
      city: "Frankfurt am Main",
    },
  };
}
