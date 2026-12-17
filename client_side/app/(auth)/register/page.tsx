/**
 * Register page `/register` (SCREENS S-04).
 */
import { AuthFrame } from "@/features/users/components/AuthFrame";
import { LoggedInUserRedirect } from "@/features/users/components/LoggedInUserRedirect";
import { RegistrationForm } from "@/features/users/components/RegistrationForm";

/**
 * The register page: the registration form inside the auth frame. A user
 * who opens it while logged in goes on to `/dashboard` (SCREENS §1.1) and
 * sees no part of the frame (MEMORY D-237).
 *
 * @returns The page content.
 */
export default function RegisterPage() {
  return (
    <LoggedInUserRedirect>
      <AuthFrame>
        <RegistrationForm />
      </AuthFrame>
    </LoggedInUserRedirect>
  );
}
