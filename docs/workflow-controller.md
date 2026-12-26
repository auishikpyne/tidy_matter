# Workflow controller (contract)

Status: 2026-12-01. Code: `backend/verdikt/workflow.py`. Tests:
`tests/test_workflow_rules.py` (rules) and the end-to-end case tests.

## Job

Say, for every case, **where it is** and **what happens next, by whom**. One
piece of code decides this for the whole app, from the real state of the case.
No AI. It never does the work itself and never makes a lawyer's decision: each
step keeps its own rules and its own person (client, firm or lawyer).

## The steps, in order

| # | Step | Done when | Whose turn |
|---|---|---|---|
| 1 | Interview | The client finished the interview. (Before that: someone on the case can sign in.) | Client (firm first invites) |
| 2 | Strategy | Every interview answer is checked, and the latest strategy is confirmed and up to date. | Lawyer |
| 3 | Document list | The document list was approved and sent to the client. | Firm |
| 4 | Collecting documents | Every needed document has a file sent to the firm (or is accepted). | Client |
| 5 | Reviewing documents | Every needed document is accepted, no file waits for review, and every difference in the details has a lawyer's note. | Firm |
| 6 | Preparing forms | Every form answer is confirmed (gate 3's form lines). | Firm |
| 7 | Final review | A lawyer approved the case for filing, and the package is unchanged since. | Lawyer |
| 8 | Ready to file | — | Lawyer files with USCIS |

The current step is the **first step that is not done**. The same checks as
the screens are used (gate 3's checklist, the strategy state), so the step and
the screens always agree.

## Going back

Because the step is worked out from the real state each time, a case **moves
back** when something it relied on breaks, and the "Next" line says why. For
example:
- answers change after the strategy was confirmed → back to **Strategy**
  ("Answers changed after the strategy was confirmed…");
- a document is sent back to the client → back to **Collecting documents**;
- a form answer changes after approval → back to **Final review**
  ("The package changed after the approval…").

## Where it is used

- The case list: the stage column and whose turn it is.
- The case page: a short progress line with the next action and a button to
  the right tab.
- `cases.current_step` keeps the latest step. It is written only by the
  controller, when a staff member opens the case or the case list, so every
  change is in the audit log (the history of how the case moved).

## What it does not do

- No step is skipped or forced by hand. A lawyer changes the case (checks an
  answer, sends a document back), and the step follows.
- It does not send emails or reminders (that is Agent 7, after the pilot).
- It does not file with USCIS.
