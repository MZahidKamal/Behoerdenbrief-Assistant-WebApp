/**
 * Names for the API types of the cases (API_DESIGN §4.4).
 */
import type { components } from "@/lib/api/schema";

/** One case in the list of `GET /api/v1/cases`. */
export type CaseSummary = components["schemas"]["CaseSummaryResponse"];

/** The list of `GET /api/v1/cases`. */
export type CaseList = components["schemas"]["CaseListResponse"];

/** One case with its whole history. */
export type CaseDetail = components["schemas"]["CaseResponse"];

/** One contact in the history of a case. */
export type CaseContact = components["schemas"]["CaseContactResponse"];

/** One number in the history of a case. */
export type CaseNumber = components["schemas"]["CaseNumberResponse"];

/** The authority of a case. */
export type CaseAuthority = components["schemas"]["CaseAuthorityResponse"];
