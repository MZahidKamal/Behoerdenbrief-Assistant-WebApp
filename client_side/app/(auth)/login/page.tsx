/**
 * Login page `/login` (SCREENS S-03).
 */
import { LoggedInUserRedirect } from "@/features/users/components/LoggedInUserRedirect";
import { LoginForm } from "@/features/users/components/LoginForm";

/**
 * The login page: the login form inside the auth layout. A user who opens
 * it while logged in goes on to `/dashboard` (SCREENS §1.1).
 *
 * @returns The page content.
 */
export default function LoginPage() {
  return (
    <LoggedInUserRedirect>
      <LoginForm />
    </LoggedInUserRedirect>
  );
}
