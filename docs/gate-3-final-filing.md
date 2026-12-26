# Gate 3: final review and approval for filing (contract)

Status: built 2026-12-01. Pilot track step 8. Code follows this contract and
its tests (`tests/test_filing_rules.py`, `tests/test_verdikt_filing.py`).

## Job

One place, the **Filing** tab of a case, where the lawyer sees whether the
whole package is ready, and approves it for filing. **Code only. No AI.**

Verdikt never files with USCIS. The lawyer files.

## The checklist (code decides each line)

| Line | Passes when | Where to fix |
|---|---|---|
| Interview | The client finished the interview and every interview answer is checked | Interview answers |
| Strategy | The latest strategy is confirmed and the answers did not change since | Strategy |
| Documents | The document list was sent; every needed request (not waived) has an accepted document; no sent file waits for review | Documents |
| Details | Every detail that differs, needs a check (extra name part), or has a reading the checker was not sure of, was looked at by a lawyer for the values shown now | Documents (Do the details match?) |
| Each form (I-130, I-130A) | Every required question is confirmed; no answer waits for "Check again"; no suggestion or disagreement is left, even on optional questions; the PDF fills and every box reads back exactly | Forms |
| The forms agree with each other | The same fact has the same answer everywhere it is asked (names, contact details and address on the I-130 and I-130A; the marriage) | Forms |

Listed for the lawyer, never blocking:
- optional ("if any") questions with no value from any source: left blank;
- the form boxes the app does not fill, each named by part and item;
- details with only one source so far.

## Looking at a difference (Details line)

On the Documents tab, the lawyer writes a short note for each detail that
needs a look (for example "Same person: the passport uses the English
spelling") and presses **Mark as looked at**.

- Saved in `verdikt.crossmatch_reviews` with a fingerprint of the values
  shown. If any value changes later (a new document, a new reading), the note
  no longer counts and the detail needs a look again.
- Only an attorney or admin can do this. Append-only.
- It does not choose a value or change any fact; the forms are where values
  are confirmed.

## Approving

- Only an **attorney or admin**, and only when every line passes.
- The lawyer ticks "I reviewed the whole package" and may add a note.
- The approval saves a **frozen copy of the package** with its fingerprint:
  the confirmed answers of each form, every document and its review state,
  the details and their notes, and the strategy run. Saved on the gate
  decision (`gate_decisions.package`, `package_hash`), append-only.
- The screen sends the fingerprint it showed. If the package changed in the
  meantime, the approval is refused ("Something changed; review again").

## After approval

- The case shows **Ready to file** on the case list and the case page, and
  the lawyer downloads the filled forms from the Filing tab.
- The approval counts only while the package is **exactly** the one
  approved. Any change (a new upload, a review, a confirmed answer, a new
  reading, a changed interview answer) ends it: the case shows "Approve
  again" and the checklist says what to look at.
- The **approved version** of each form can still be opened: it is rebuilt from
  the frozen package after its fingerprint is checked. A PDF made from changed
  answers says "not approved for filing" on every page (2026-12-23).
- The lawyer can **withdraw** an approval with a reason (kept on the record).

## What gate 3 does not do

- It does not file, and it does not judge legal questions (for example
  whether the marriage evidence is strong enough). That is the attorney's
  call, and later Agent 6 (red team).
- It does not check G-1145 (not built yet; optional).

## Where the code is

| Part | File |
|---|---|
| Checklist rules (pure) and gathering | `backend/verdikt/filing.py` |
| API | `backend/verdikt/filing.py` (router) |
| Detail reviews | `backend/verdikt/crossmatch.py`, `backend/verdikt/cases.py` |
| Database | `supabase/migrations/20261201000000_final_filing_gate.sql` |
| Screen | `src/components/case/FilingPanel.tsx`, `CrossMatchPanel.tsx` |
