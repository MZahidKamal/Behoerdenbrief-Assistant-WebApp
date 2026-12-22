/**
 * Not-found page (SCREENS S-25): shown for every URL without a route and
 * for every notFound() call, inside the root layout with its header. It
 * replaces the built-in Next.js page, whose dark-mode body style could
 * turn the next page black (MEMORY K-64, D-235).
 */
import { ArrowRight } from "lucide-react";
import type { Metadata } from "next";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";

import { LostLetterPicture } from "@/components/ui/LostLetterPicture";
import { NotFoundStartPageLink } from "@/components/ui/NotFoundStartPageLink";
import { UserPageTitle } from "@/components/ui/UserPage";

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
 * The not-found page (S-25 v2.1 spec.md): a heading, one sentence and a
 * link to the start page, beside the picture of a lost letter from 1024px,
 * else above it. It stays a Server Component, because Next.js sends the
 * root not-found page with every route; only the link is a Client
 * Component.
 *
 * @returns The page content.
 */
export default function NotFoundPage() {
  const translateNotFound = useTranslations("notFound");

  // The section reaches to the edges of the root layout and cuts there what
  // the picture draws outside, so the page never scrolls sideways.
  return (
    <section className="-mx-4 grid items-center gap-10 overflow-x-clip px-4 pt-4 pb-10 md:-mx-6 md:px-6 md:pt-8 md:pb-14 lg:-mx-10 lg:min-h-[656px] lg:grid-cols-2 lg:gap-12 lg:px-10 lg:pb-16">
      <div className="flex max-w-[520px] flex-col gap-5">
        <span
          aria-hidden="true"
          className="font-mono text-small font-medium tracking-[0.14em] text-brand-amber"
        >
          404
        </span>
        <UserPageTitle title={translateNotFound("title")} />
        <p className="text-lead text-muted-foreground">
          {translateNotFound("text")}
        </p>
        <NotFoundStartPageLink>
          {translateNotFound("startPageLink")}
          <ArrowRight
            aria-hidden="true"
            data-icon="inline-end"
            className="size-4"
          />
        </NotFoundStartPageLink>
      </div>
      <LostLetterPicture />
    </section>
  );
}
