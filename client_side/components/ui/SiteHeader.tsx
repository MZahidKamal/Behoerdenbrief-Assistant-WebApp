/**
 * Top bar with the app name, shown above every page.
 *
 * @returns The page header.
 */
export function SiteHeader() {
  // The app name is a plain word mark for now (UI_DESIGN §18.1).
  // T-049 moves this text into the message files (RULES §5).
  return (
    <header className="border-b border-border bg-card">
      <div className="mx-auto flex h-16 w-full max-w-7xl items-center px-4 md:px-6 lg:px-8">
        <p className="text-h3 text-foreground">Behördenbrief Assistant</p>
      </div>
    </header>
  );
}
