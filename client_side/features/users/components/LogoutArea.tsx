"use client";

/**
 * The logout state of the site header (SECURITY §4.2, MEMORY D-234): one
 * logout mutation for the Logout button and the compact error alert under
 * the header.
 */
import { useTranslations } from "next-intl";
import { createContext, useContext, useEffect, type ReactNode } from "react";

import { Alert, AlertTitle } from "@/components/ui/alert";
import { useLogOut } from "@/features/users/hooks/useLogOut";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { cn } from "@/lib/class-name-merge";

// The logout mutation that LogoutArea shares with the Logout button.
type LogOutMutation = ReturnType<typeof useLogOut>;

const LogOutMutationContext = createContext<LogOutMutation | null>(null);

/**
 * Give the logout mutation of the surrounding {@link LogoutArea}.
 *
 * @returns The TanStack Query logout mutation.
 * @throws Error when no LogoutArea is around the caller.
 */
export function useLogOutMutation(): LogOutMutation {
  const logOut = useContext(LogOutMutationContext);
  if (logOut === null) {
    throw new Error("useLogOutMutation needs a LogoutArea around it.");
  }
  return logOut;
}

/**
 * Props of {@link LogoutArea}.
 */
type LogoutAreaProps = {
  /** The site header, rendered on the server. */
  children: ReactNode;
};

/**
 * Holds the logout mutation of the site header. It shows the header and,
 * under it, the compact error alert when the logout threw (site header
 * spec.md §3.1).
 *
 * @param props - See {@link LogoutAreaProps}.
 * @returns The header and the alert area.
 */
export function LogoutArea({ children }: LogoutAreaProps) {
  const translateLogout = useTranslations("logout");
  const { status, hasLogoutFailed } = useAuthSession();
  const logOut = useLogOut();
  const { reset: resetLogOut } = logOut;

  // The error belongs to the Logout button, which shows only while a user
  // is logged in. When no user is logged in, the error is cleared, so it
  // does not come back after the next login. A running logout keeps its
  // state, or its error would be lost.
  useEffect(() => {
    if (status !== "authenticated" && status !== "logging_out") {
      resetLogOut();
    }
  }, [status, resetLogOut]);

  return (
    <LogOutMutationContext value={logOut}>
      {children}
      {/* Only a thrown logout error shows (useLogOut), also of a logout that
          the app started itself, for example after a 401. The error Alert
          has role="alert", so screen readers read it out; the focus does
          not move. It sits on the right, inside the 1180px content. */}
      {(logOut.isError || hasLogoutFailed) && status === "authenticated" && (
        <div
          className={cn(
            "mx-auto flex w-full max-w-[1180px] justify-end px-4 pt-3",
            "md:px-6 lg:px-10",
          )}
        >
          {/* design.html: an error alert with a title only (the
              developer's look decision). */}
          <Alert
            variant="error"
            className="flex w-auto items-center gap-x-2.5 gap-y-0 *:[svg]:mt-0"
          >
            <AlertTitle>{translateLogout("errorText")}</AlertTitle>
          </Alert>
        </div>
      )}
    </LogOutMutationContext>
  );
}
