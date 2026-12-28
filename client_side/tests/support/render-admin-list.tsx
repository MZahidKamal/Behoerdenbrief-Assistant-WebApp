/**
 * Renders the view of an admin list for the component tests. The query client
 * is the real one of the app, so its own reloads and retries count too.
 */
import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";

import { createQueryClient } from "@/lib/query-client";
import englishMessages from "@/messages/en.json";

/**
 * Put a view into the providers that it needs.
 *
 * @param view - The view.
 * @param queryClient - The query client of the test.
 * @returns The element to render.
 */
export function wrapAdminListView(
  view: ReactNode,
  queryClient: QueryClient,
): ReactNode {
  return (
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>{view}</QueryClientProvider>
    </NextIntlClientProvider>
  );
}

/**
 * Render a view.
 *
 * @param view - The view.
 * @returns The query client, to look into the cache.
 */
export function renderAdminListView(view: ReactNode): QueryClient {
  const queryClient = createQueryClient();
  render(wrapAdminListView(view, queryClient));
  return queryClient;
}

/**
 * Wait for a card and give it.
 *
 * @param title - The title of the card.
 * @returns The list item with the card.
 */
export async function findAdminListCard(title: string): Promise<HTMLElement> {
  const heading = await screen.findByRole("heading", { level: 2, name: title });
  return heading.closest("li") as HTMLElement;
}

/**
 * Give the values of a card in their order. A missing value is the dash with
 * its text for screen readers.
 *
 * @param card - The list item with the card.
 * @returns The text of each value.
 */
export function getAdminListValues(card: HTMLElement): Array<string | null> {
  return within(card)
    .getAllByRole("definition")
    .map((value) => value.textContent);
}

/** The text of a missing value, with the hidden text for screen readers. */
export const missingValueText = `—${englishMessages.adminLists.missingValue}`;
