import { LoggedInUserRedirect } from "@/features/users/components/LoggedInUserRedirect";

/**
 * Start page placeholder until the real pages are built.
 * The root layout gives the main element around it. A logged-in user goes
 * on to `/dashboard` (SCREENS §1.1).
 *
 * @returns An empty section.
 */
export default function HomePage() {
  return (
    <section>
      <LoggedInUserRedirect />
    </section>
  );
}
