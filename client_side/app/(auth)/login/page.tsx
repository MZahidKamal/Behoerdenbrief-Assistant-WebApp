/**
 * Login page `/login` (SCREENS S-03).
 */
import { AuthFrame } from "@/features/users/components/AuthFrame";
import { LoggedInUserRedirect } from "@/features/users/components/LoggedInUserRedirect";
import { LoginForm } from "@/features/users/components/LoginForm";

/**
 * The login page: the login form inside the auth frame. A user who opens
 * it while logged in goes on to `/dashboard` (SCREENS §1.1) and sees no
 * part of the frame (MEMORY D-237).
 *
 * @returns The page content.
 */
export default function LoginPage() {
  return (
    <LoggedInUserRedirect>
      <AuthFrame>
        <LoginForm />
      </AuthFrame>
    </LoggedInUserRedirect>
  );
}
