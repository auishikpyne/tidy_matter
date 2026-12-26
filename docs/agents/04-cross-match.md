# Agent 4: Cross-match (contract)

Status: draft for attorney review, 2026-11-24. Pilot track step 7. Code follows
this contract and its tests (`tests/test_crossmatch_rules.py`,
`tests/test_verdikt_cases.py`).

## Job

Show the lawyer, in one place, whether the same detail says the same thing
everywhere it appears: the case record (names the firm entered), the client's
interview answers, and the details read from uploaded documents. A mismatch
on a form or between documents is a common reason USCIS asks for more
evidence, so the lawyer fixes it before filing.

**Code only. No AI.** The same inputs always give the same result.

Agent 4 does **not** decide which value is right, change any fact, or tell
the client anything. It points at the difference; the lawyer decides.

## What it compares (F2A)

The list lives in `backend/verdikt/crossmatch.py` (`CHECKS`, one list per case
type; a new category adds its own list).

| Check | Person | Compared across |
|---|---|---|
| Full name | Petitioner | case record, green card, marriage certificate |
| Full name | Beneficiary | case record, passport, birth certificate, marriage certificate |
| Date of birth | Petitioner | green card (and any other upload that shows it) |
| Date of birth | Beneficiary | passport, birth certificate |
| Passport number | Beneficiary | every passport uploaded |
| Date of marriage | Both | interview answer, marriage certificate |
| How the earlier marriage ended | Each | interview answer, divorce or death record |

On the marriage certificate, the husband's and wife's names are matched to
the two spouses by code (the closer name), so the certificate's order does
not matter.

## Which values are used

- **Case record:** the names entered when the case was created.
- **Interview:** the answer the lawyer checked; otherwise the client's latest
  answer, marked "not checked yet". Answers marked Wrong are never used.
- **Documents:** details read by the document checker (Agent 3) from
  documents that were not rejected. A reading the checker was **not sure of**
  (low confidence) is shown but **never** used to say "matches" or
  "differs": it needs a person.

## Results

- **Differs:** two sure values do not agree. The plain message names both
  values and where each comes from.
- **Check:** names agree except that one has extra name parts (for example a
  middle name missing). The lawyer decides if that is fine.
- **Matches:** every sure value agrees.
- **Not enough to compare:** fewer than two sure values yet (for example the
  document is not uploaded). Listed, never counted as a match.

How values are compared:
- names: letters only, any order, any case ("ISLAM, Sadia" = "Sadia Islam");
  spelling differences are **Differs** (no guessing about nicknames or
  transliteration). A name in another alphabet, or that differs only by accents,
  is always **Check**, never a match (2026-12-23);
- dates: the same calendar date;
- other values: the same value, ignoring case.

## Output

Per check: title, person, result, a plain message, and every value with its
source (document name and file, or "Interview", or "Case record") and whether
it was sure. Shown on the Documents tab as one table (detail, what each source
says, result), differences first; details with no value yet are listed in one
line under the table.

## A lawyer looks at it (gate 3, added 2026-12-01)

A detail **needs a look** when it is Differs or Check, or when any value is
not sure (an unsure value is never a match or a difference, so it could hide
one). Before filing, an attorney or admin adds a short note to each such
detail ("Mark as looked at"): why it is fine, or what was done.

- The note is tied to a fingerprint of the values shown (`values_hash`: each
  source, file, value and whether it was sure, in a fixed order). If any value
  changes, the old note no longer counts and the detail needs a new look.
- Notes are saved in `verdikt.crossmatch_reviews`: never edited or deleted,
  added only by an attorney or admin in their own name (database rule).
- A note does not change the documents or the forms; the lawyer fixes those
  where they belong. The Filing tab (gate 3) is blocked until every detail
  that needs a look has a note for its current values.
- Details "Not enough to compare" that need no look are listed on the Filing
  tab as "Not compared", for the lawyer to check by hand.

