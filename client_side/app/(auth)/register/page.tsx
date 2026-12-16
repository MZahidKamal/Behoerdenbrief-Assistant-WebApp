/**
 * Register page `/register` (SCREENS S-04).
 */
import { LoggedInUserRedirect } from "@/features/users/components/LoggedInUserRedirect";
import { RegistrationForm } from "@/features/users/components/RegistrationForm";

/**
 * The register page: the registration form inside the auth layout. A user
 * who opens it while logged in goes on to `/dashboard` (SCREENS §1.1).
 *
 * @returns The page content.
 */
export default function RegisterPage() {
  return (
    <LoggedInUserRedirect>
      <RegistrationForm />
    </LoggedInUserRedirect>
  );
}
