// Everything the screens need to know about a case type, in one place.
// To add a new category (F1, F2B, F3, F4...), add one entry to CASE_TYPES.
// The screens read from here and never hard-code a category.
//
// The keys match `cases.case_type` in the database and DOCUMENTS in
// backend/verdikt/legal/documents.py.

export type PersonRole = 'petitioner' | 'beneficiary';

export interface CaseTypeInfo {
  /** Short name shown on the case, for example "F2A consular". */
  name: string;
}

export const CASE_TYPES: Record<string, CaseTypeInfo> = {
  F2A_CONSULAR: {
    name: 'F2A consular',
  },
};

/** The same for every case type: the petitioner files, the beneficiary gets the visa. */
const ROLE_TITLE: Record<PersonRole, string> = { petitioner: 'Petitioner', beneficiary: 'Beneficiary' };
const ROLE_ORDER: Record<PersonRole, number> = { petitioner: 0, beneficiary: 1 };

export function caseTypeName(caseType: string): string {
  return CASE_TYPES[caseType]?.name ?? caseType;
}

/** "Petitioner" */
export function roleTitle(role: PersonRole): string {
  return ROLE_TITLE[role];
}

/** Petitioner first, because they start the case. */
export function sortPeople<T extends { role: PersonRole }>(people: T[]): T[] {
  return [...people].sort((a, b) => ROLE_ORDER[a.role] - ROLE_ORDER[b.role]);
}
