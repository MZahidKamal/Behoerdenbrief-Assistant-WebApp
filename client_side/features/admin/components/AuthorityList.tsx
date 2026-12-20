"use client";

/**
 * The list of authorities on the admin authorities page (SCREENS S-17;
 * PRD AD-01): one card for each authority with its name, description,
 * status, other names, indexed knowledge sources and last change, and the
 * buttons to edit it and to activate or deactivate it. A list of cards
 * needs no sideways scroll on a phone (DESIGN_HANDOFF §5).
 */
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { AdminAuthority } from "@/features/admin/authority-types";
import { getTodayInBerlin } from "@/lib/berlin-date";
import { formatIsoDateAsGermanDate } from "@/lib/german-date";

/** Give the id of the Edit button of one authority. */
export function getEditButtonId(authorityId: string): string {
  return `authority-edit-${authorityId}`;
}

/** Give the id of the Activate or Deactivate button of one authority. */
export function getToggleButtonId(authorityId: string): string {
  return `authority-toggle-${authorityId}`;
}

/** The props of the authority list. */
type AuthorityListProps = {
  /** The authorities in the order the server gave them. */
  authorities: AdminAuthority[];
  /** The id of the authority whose status is being saved, or null. */
  savingAuthorityId: string | null;
  /** Called when the Edit button of an authority is pressed. */
  onEdit: (authority: AdminAuthority) => void;
  /** Called when the Activate or Deactivate button is pressed. */
  onToggleActive: (authority: AdminAuthority) => void;
};

/**
 * Give the date of a time stamp as DD.MM.YYYY in Berlin time (the same
 * day the backend uses, MEMORY D-189).
 *
 * @param timeStamp - An ISO date and time from the API.
 * @returns The date, for example `20.12.2026`.
 */
function formatChangeDate(timeStamp: string): string {
  return formatIsoDateAsGermanDate(getTodayInBerlin(new Date(timeStamp)));
}

/**
 * The list of authority cards.
 *
 * @param props - The component props.
 * @param props.authorities - The authorities to show.
 * @param props.savingAuthorityId - The authority whose status is saving.
 * @param props.onEdit - Called with the authority to edit.
 * @param props.onToggleActive - Called with the authority to switch.
 * @returns The list of cards.
 */
export function AuthorityList({
  authorities,
  savingAuthorityId,
  onEdit,
  onToggleActive,
}: AuthorityListProps) {
  const translateAuthorities = useTranslations("adminAuthorities");

  return (
    <ul
      aria-label={translateAuthorities("listLabel")}
      className="flex flex-col gap-4"
    >
      {authorities.map((authority) => (
        <li key={authority.id}>
          <Card>
            <CardContent className="flex min-w-0 flex-col gap-4">
              <div className="flex min-w-0 flex-col gap-1">
                <h2
                  lang="de"
                  className="text-h3 break-words text-foreground"
                >
                  {authority.display_name}
                </h2>
                {authority.description !== null && (
                  <p lang="de" className="text-body break-words text-foreground">
                    {authority.description}
                  </p>
                )}
              </div>

              <dl className="flex min-w-0 flex-col gap-3">
                <div>
                  <dt className="text-small text-muted-foreground">
                    {translateAuthorities("statusLabel")}
                  </dt>
                  <dd className="text-body text-foreground">
                    {translateAuthorities(
                      authority.is_active ? "statusActive" : "statusInactive",
                    )}
                  </dd>
                </div>
                <div>
                  <dt className="text-small text-muted-foreground">
                    {translateAuthorities("alternativeNamesLabel")}
                  </dt>
                  <dd className="text-body break-words text-foreground">
                    {authority.alternative_names.length === 0 ? (
                      translateAuthorities("noAlternativeNames")
                    ) : (
                      <ul className="list-disc pl-5">
                        {authority.alternative_names.map((alternativeName) => (
                          <li key={alternativeName} lang="de">
                            {alternativeName}
                          </li>
                        ))}
                      </ul>
                    )}
                  </dd>
                </div>
                <div>
                  <dt className="text-small text-muted-foreground">
                    {translateAuthorities("sourcesLabel")}
                  </dt>
                  <dd className="text-body text-foreground">
                    {translateAuthorities("sourcesValue", {
                      indexed: authority.indexed_knowledge_source_count,
                      total: authority.knowledge_source_count,
                    })}
                  </dd>
                </div>
                <div>
                  <dt className="text-small text-muted-foreground">
                    {translateAuthorities("updatedLabel")}
                  </dt>
                  <dd className="text-body text-foreground">
                    {formatChangeDate(authority.updated_at)}
                  </dd>
                </div>
              </dl>

              {/* The buttons name their authority for screen readers; the
                  visible word stays inside the name. */}
              <div className="flex flex-col gap-3 md:flex-row">
                <Button
                  id={getEditButtonId(authority.id)}
                  type="button"
                  variant="outline"
                  disabled={savingAuthorityId !== null}
                  aria-label={translateAuthorities("editButtonLabel", {
                    name: authority.display_name,
                  })}
                  onClick={() => {
                    onEdit(authority);
                  }}
                >
                  {translateAuthorities("editButton")}
                </Button>
                <Button
                  id={getToggleButtonId(authority.id)}
                  type="button"
                  variant="outline"
                  isLoading={savingAuthorityId === authority.id}
                  disabled={
                    savingAuthorityId !== null &&
                    savingAuthorityId !== authority.id
                  }
                  aria-label={translateAuthorities(
                    authority.is_active
                      ? "deactivateButtonLabel"
                      : "activateButtonLabel",
                    { name: authority.display_name },
                  )}
                  onClick={() => {
                    onToggleActive(authority);
                  }}
                >
                  {translateAuthorities(
                    authority.is_active ? "deactivateButton" : "activateButton",
                  )}
                </Button>
              </div>
            </CardContent>
          </Card>
        </li>
      ))}
    </ul>
  );
}
