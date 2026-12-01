import { useTranslations } from "next-intl";

/**
 * Top bar with the app name, shown above every page. The name comes from
 * the message file of the current UI language.
 *
 * @returns The page header.
 */
export function SiteHeader() {
  const translateLayout = useTranslations("layout");

  // The app name is a plain word mark for now (UI_DESIGN §18.1).
  return (
    <header className="border-b border-border bg-card">
      <div className="mx-auto flex h-16 w-full max-w-7xl items-center px-4 md:px-6 lg:px-8">
        <p className="text-h3 text-foreground">{translateLayout("appName")}</p>
      </div>
    </header>
  );
}
