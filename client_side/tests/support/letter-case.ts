/**
 * Builders for the answers of `GET /api/v1/cases` and
 * `GET /api/v1/cases/{case_id}` (API_DESIGN §4.4). All names, numbers and
 * addresses are invented.
 */
import type { components } from "@/lib/api/schema";

type CaseSummary = components["schemas"]["CaseSummaryResponse"];
type CaseDetail = components["schemas"]["CaseResponse"];
type CaseContact = components["schemas"]["CaseContactResponse"];
type CaseNumber = components["schemas"]["CaseNumberResponse"];

/** The API path of the case list. */
export const caseListPath = "/api/v1/cases";

/** Two invented authorities. */
export const healthInsurance: CaseSummary["authority"] = {
  id: "a1111111-1111-4111-8111-111111111111",
  display_name: "Muster-Krankenkasse",
};
export const jobcenter: CaseSummary["authority"] = {
  id: "a2222222-2222-4222-8222-222222222222",
  display_name: "Jobcenter Musterstadt",
};

/** The case of the health insurance; the only one at this authority. */
export const insuranceCase: CaseSummary = {
  id: "c1111111-1111-4111-8111-111111111111",
  authority: healthInsurance,
  case_reference: {
    kind: "versichertennummer",
    label: "Versichertennummer",
    value: "A123456789",
  },
  newest_letter_date: "2026-11-12",
};

/** The first of two cases at the job centre. */
export const benefitCase: CaseSummary = {
  id: "c2222222-2222-4222-8222-222222222222",
  authority: jobcenter,
  case_reference: {
    kind: "bg_nummer",
    label: "BG-Nummer",
    value: "12345//0067890",
  },
  newest_letter_date: "2026-12-01",
};

/** The second case at the job centre; its letter has no date. */
export const objectionCase: CaseSummary = {
  id: "c3333333-3333-4333-8333-333333333333",
  authority: jobcenter,
  case_reference: {
    kind: "aktenzeichen",
    label: "Aktenzeichen",
    value: "W 77/26",
  },
  newest_letter_date: null,
};

const newestLetterId = "d1111111-1111-4111-8111-111111111111";
const olderLetterId = "d2222222-2222-4222-8222-222222222222";

/**
 * Build one contact of a case: the current one, with every value.
 *
 * @param changedFields - Fields that differ from the default contact.
 * @returns The contact as the API returns it.
 */
export function buildCaseContact(
  changedFields: Partial<CaseContact> = {},
): CaseContact {
  return {
    department: "Familienversicherung",
    officer_name: "Frau Beispiel",
    phone: "040 1234 0",
    email: "service@kasse.example",
    address: "Muster-Krankenkasse\n20099 Hamburg",
    source_letter_id: newestLetterId,
    source_letter_date: "2026-11-12",
    is_current: true,
    ...changedFields,
  };
}

/**
 * Build one number of a case: the current insurance number.
 *
 * @param changedFields - Fields that differ from the default number.
 * @returns The number as the API returns it.
 */
export function buildCaseNumber(
  changedFields: Partial<CaseNumber> = {},
): CaseNumber {
  return {
    ...insuranceCase.case_reference,
    source_letter_id: newestLetterId,
    source_letter_date: "2026-11-12",
    is_current: true,
    ...changedFields,
  };
}

/** The fields of a row that comes from an older letter. */
export const olderRowFields = {
  source_letter_id: olderLetterId,
  source_letter_date: "2026-03-05",
  is_current: false,
} as const;

/**
 * Build the detail of a case, with one current contact and its own number.
 *
 * @param caseSummary - The case in the list.
 * @param changedFields - Fields that differ, for example the history.
 * @returns The case as `GET /api/v1/cases/{case_id}` returns it.
 */
export function buildCaseDetail(
  caseSummary: CaseSummary,
  changedFields: Partial<Pick<CaseDetail, "contacts" | "reference_numbers">> = {},
): CaseDetail {
  return {
    id: caseSummary.id,
    authority: caseSummary.authority,
    case_reference: caseSummary.case_reference,
    reference_numbers: [
      buildCaseNumber({
        ...caseSummary.case_reference,
        source_letter_date: caseSummary.newest_letter_date,
      }),
    ],
    contacts: [
      buildCaseContact({ source_letter_date: caseSummary.newest_letter_date }),
    ],
    ...changedFields,
  };
}
