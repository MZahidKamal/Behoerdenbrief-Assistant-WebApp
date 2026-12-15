/**
 * Register page `/register` (SCREENS S-04).
 */
import { RegistrationForm } from "@/features/users/components/RegistrationForm";

/**
 * The register page: the registration form inside the auth layout.
 *
 * @returns The page content.
 */
export default function RegisterPage() {
  return <RegistrationForm />;
}
