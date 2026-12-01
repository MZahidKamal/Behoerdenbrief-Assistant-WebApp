"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { getQueryClient } from "@/lib/query-client";

/**
 * Props of the QueryProvider component.
 */
export type QueryProviderProps = {
  /** The part of the app that may use TanStack Query hooks. */
  children: ReactNode;
};

/**
 * Gives the TanStack Query client to every component inside it, so
 * their hooks can load API data and share one cache (MEMORY D-141).
 *
 * @param props - The component props.
 * @param props.children - The part of the app that may use TanStack Query hooks.
 * @returns The children inside the query client provider.
 */
export function QueryProvider({ children }: QueryProviderProps) {
  // The server gets a new client for each render. The browser always
  // gets the same client, so its cache is kept (lib/query-client.ts).
  return (
    <QueryClientProvider client={getQueryClient()}>
      {children}
    </QueryClientProvider>
  );
}
