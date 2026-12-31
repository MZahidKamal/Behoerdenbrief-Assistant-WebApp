/**
 * What the case lookup offers and what is chosen (SCREENS S-09; PRD C-03):
 * first an authority, then one of its cases. No React in here.
 */
import type {
  CaseAuthority,
  CaseContact,
  CaseDetail,
  CaseNumber,
  CaseSummary,
} from "@/features/cases/case-types";

/** One authority with the cases of the user there. */
export type AuthorityCases = {
  authority: CaseAuthority;
  /** Never empty, in the order of the API. */
  cases: CaseSummary[];
};

/** The ids that the user has chosen; null without a choice. */
export type CaseChoice = {
  authorityId: string | null;
  caseId: string | null;
};

/** The chosen authority and the chosen case, as far as they are known. */
export type ChosenCase = {
  authorityCases: AuthorityCases | null;
  caseSummary: CaseSummary | null;
};

/**
 * Put the cases of each authority together. The order of the API stays.
 *
 * @param caseSummaries - The cases of the user.
 * @returns The authorities with their cases.
 */
export function groupCasesByAuthority(
  caseSummaries: readonly CaseSummary[],
): AuthorityCases[] {
  const casesByAuthorityId = new Map<string, AuthorityCases>();
  for (const caseSummary of caseSummaries) {
    const { authority } = caseSummary;
    const authorityCases = casesByAuthorityId.get(authority.id);
    if (authorityCases === undefined) {
      casesByAuthorityId.set(authority.id, { authority, cases: [caseSummary] });
    } else {
      authorityCases.cases.push(caseSummary);
    }
  }
  return Array.from(casesByAuthorityId.values());
}

/** Give the only item, else the item that the user has chosen. */
function pickItem<Item>(
  items: readonly Item[],
  isChosen: (item: Item) => boolean,
): Item | null {
  return items.length === 1 ? items[0] : (items.find(isChosen) ?? null);
}

/**
 * Find what is chosen. The only authority, and the only case of an
 * authority, are chosen already. A choice that the list does not have any
 * more counts as no choice.
 *
 * @param authorities - The authorities with their cases.
 * @param choice - The ids that the user has chosen.
 * @returns The chosen authority and the chosen case.
 */
export function findChosenCase(
  authorities: readonly AuthorityCases[],
  choice: CaseChoice,
): ChosenCase {
  const authorityCases = pickItem(
    authorities,
    ({ authority }) => authority.id === choice.authorityId,
  );
  const caseSummary = pickItem(
    authorityCases?.cases ?? [],
    ({ id }) => id === choice.caseId,
  );
  return { authorityCases, caseSummary };
}

/** The history of a case, split into what is current and what is older. */
export type CaseHistory = {
  currentContact: CaseContact | null;
  olderContacts: CaseContact[];
  /** One kind can have several current numbers (MEMORY D-383). */
  currentNumbers: CaseNumber[];
  olderNumbers: CaseNumber[];
};

/**
 * Split the history of a case. Only the server decides what is current.
 *
 * @param caseDetail - The case with its history.
 * @returns The current and the older rows, in the order of the API.
 */
export function splitCaseHistory({
  contacts,
  reference_numbers: numbers,
}: CaseDetail): CaseHistory {
  return {
    currentContact: contacts.find((contact) => contact.is_current) ?? null,
    olderContacts: contacts.filter((contact) => !contact.is_current),
    currentNumbers: numbers.filter((number) => number.is_current),
    olderNumbers: numbers.filter((number) => !number.is_current),
  };
}
