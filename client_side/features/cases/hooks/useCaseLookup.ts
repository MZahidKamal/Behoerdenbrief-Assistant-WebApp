/**
 * Hook with the state of the case lookup on the home page (SCREENS S-09;
 * PRD C-03): the authorities, what is chosen, and the detail of the case.
 */
import { useState } from "react";

import {
  findChosenCase,
  groupCasesByAuthority,
  type CaseChoice,
} from "@/features/cases/case-choice";
import {
  isCaseGoneError,
  useCaseDetail,
  useCaseList,
} from "@/features/cases/hooks/useCases";

const noChoice: CaseChoice = { authorityId: null, caseId: null };

/**
 * Give the state of the case lookup and the functions that change it.
 *
 * @returns The queries, the choices and what is chosen.
 */
export function useCaseLookup() {
  const caseListQuery = useCaseList();
  const [choice, setChoice] = useState(noChoice);
  const [hasUserChosen, setHasUserChosen] = useState(false);
  const [goneCaseIds, setGoneCaseIds] = useState<readonly string[]>([]);
  const [isGoneMessageShown, setIsGoneMessageShown] = useState(false);

  // A case that is gone never comes back under its id. Without it here, an
  // old list cannot open it again and again.
  const authorities = groupCasesByAuthority(
    (caseListQuery.data?.items ?? []).filter(
      ({ id }) => !goneCaseIds.includes(id),
    ),
  );
  const { authorityCases, caseSummary } = findChosenCase(authorities, choice);
  const caseDetailQuery = useCaseDetail(caseSummary?.id ?? null);

  // Set during render (React's pattern for storing information from earlier
  // renders); the next render has no longer this case.
  if (caseSummary !== null && isCaseGoneError(caseDetailQuery.error)) {
    setGoneCaseIds([...goneCaseIds, caseSummary.id]);
    setIsGoneMessageShown(true);
  }

  /** Keep a choice of the user; the old message is not needed any more. */
  const changeChoice = (nextChoice: CaseChoice) => {
    setChoice(nextChoice);
    setHasUserChosen(true);
    setIsGoneMessageShown(false);
  };

  return {
    caseListQuery,
    authorities,
    authorityCases,
    caseSummary,
    caseDetailQuery,
    /** False while only the page itself has chosen something. */
    hasUserChosen,
    isGoneMessageShown,
    /** Choose an authority; the case of the old one is not chosen any more. */
    chooseAuthority: (authorityId: string | null) => {
      changeChoice({ authorityId, caseId: null });
    },
    /** Choose a case of the chosen authority. */
    chooseCase: (caseId: string | null) => {
      changeChoice({
        authorityId: authorityCases?.authority.id ?? null,
        caseId,
      });
    },
  };
}
