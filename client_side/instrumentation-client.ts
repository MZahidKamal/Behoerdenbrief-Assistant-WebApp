/**
 * Browser setup that Next.js runs before the app becomes interactive.
 * It starts Sentry only when `NEXT_PUBLIC_SENTRY_DSN` is set
 * (SECURITY §15).
 */
import { initializeSentry } from "@/lib/sentry/initialize-sentry";

initializeSentry(process.env.NEXT_PUBLIC_SENTRY_DSN);
