/**
 * Not-found page (SCREENS S-25): shown for every URL without a route and
 * for every notFound() call, inside the root layout with its header. It
 * replaces the built-in Next.js page, whose dark-mode body style could
 * turn the next page black (MEMORY K-64, D-235).
 */
import { cn } from "@/lib/class-name-merge";
import type { Metadata } from "next";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";

import { buttonVariants } from "@/components/ui/button";

/**
 * Page title of the not-found page, in the UI language of the request.
 *
 * @returns The head data of the not-found page.
 */
export async function generateMetadata(): Promise<Metadata> {
  const translateNotFound = await getTranslations("notFound");
  return { title: translateNotFound("title") };
}

/**
 * The not-found page: a heading, one sentence and a link to the start
 * page. It stays a Server Component, because Next.js sends the root
 * not-found page with every route.
 *
 * @returns The page content.
 */
export default function NotFoundPage() {
  const translateNotFound = useTranslations("notFound");

  // The link always leads to "/"; a logged-in user is sent on from there
  // to the dashboard (SCREENS §1.1, MEMORY D-235).
  return (
    <section className="mx-auto flex w-full max-w-xl flex-col items-start gap-4">
      <h1 className="text-h1 text-foreground">{translateNotFound("title")}</h1>
      <p className="text-body text-muted-foreground">
        {translateNotFound("text")}
      </p>
      <Link href="/" className={cn(buttonVariants(), "no-underline")}>
        {translateNotFound("startPageLink")}
      </Link>
    </section>
  );
}
