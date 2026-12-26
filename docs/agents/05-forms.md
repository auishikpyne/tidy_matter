# Agent 5: Form filling (contract)

Status: draft for attorney review, 2026-11-25. Pilot track step 8. Code follows
this contract and its tests (`tests/test_forms_rules.py`, `tests/test_verdikt_forms.py`).

## Job

Prepare Form I-130 from what the case already holds, so nobody types the same
details again. **Code only. No AI.** The lawyer confirms every answer; only
confirmed answers go into the PDF. Verdikt never files with USCIS: the lawyer
files (on paper, or by copying into the USCIS online form).

Form: I-130, edition **04/01/24** (current on uscis.gov, checked 2026-11-25),
`backend/data/blank_forms/i-130.pdf`. Filled **by field name**, never by page
position.

## Where an answer comes from

Each form question in the map (`backend/verdikt/forms/i130.py`) lists its
possible sources, and who supplies it if none has it (client or firm):

| Source | Used when |
|---|---|
| A document reading | The document was **accepted** by the firm, and the reading is sure (confidence 0.75 or more) |
| An interview answer | The lawyer marked it correct (verified) |
| The case type | The answer follows from it, e.g. F2A is a petition for a spouse by a green card holder. Shown with the reason |
| The lawyer | Typed or confirmed on the Forms tab |

## The state of each answer (code decides)

| State | Meaning | PDF |
|---|---|---|
| Confirmed | The lawyer confirmed or typed it (or it follows from the case type) | Filled |
| Suggested | The sources agree on one value | **Blank** until confirmed |
| Differs | The sources disagree. All values are shown with their source | **Blank** until the lawyer picks |
| Missing | No source has it. Shows who should supply it | Blank |

Confirming saves a verified fact (`i130.<question>`, source "attorney") that
names where the value came from. A change adds a new fact and marks the old
one superseded; nothing is edited or deleted.

## Checks (fail closed)

- A value must fit the form: dates as real dates (filled as mm/dd/yyyy),
  choices from the question's list, text no longer than the form's box.
  A value that does not fit is refused when confirmed.
- Text shrinks from 10 to 8 pt to fit its box. Text that still does not fit, or
  that the form cannot print (for example Bangla), is refused (2026-12-23).
- When a newer source disagrees with a confirmed answer it shows **Check again**,
  until the lawyer presses Keep my answer or changes it.
- **Add by hand** lists what the forms need and Verdikt does not fill: the
  beneficiary's spouse and children, and gaps in five years of homes or jobs.
- A PDF made before approval, or changed after it, says so on every page.
- After filling, code opens the new PDF and reads **every** filled box back.
  If any box does not hold exactly the confirmed value, no PDF is given.
- Questions not in the map are left blank. The screen lists every such box by
  part and item number, in the form's own words (`forms/left.py`, 2026-12-24).
- **The two forms must agree.** The spouse's names, phones, email and address
  are on both the I-130 and the I-130A, and the marriage is asked twice on the
  I-130. When a confirmed answer differs from the other place, both rows show
  **Forms differ** and the case cannot be approved (`forms/agree.py`, 2026-12-24).
- A tick box is filled by switching it on, not by copying its "on" name: the
  "Apt." box's name is "APT " (with a space), which copying left empty, so no
  PDF was made for an address with an apartment (found by gate 3,
  2026-12-01). A test now fills every choice of every question on both forms
  and reads each box back.

## The client's answers

What only the client knows (addresses, 5-year address and work history,
parents, contact details, other names, city of birth) is asked once, in the
client's follow-up questions (`backend/verdikt/followup/questions.py`), after
the strategy is confirmed. The firm sends them from the Forms tab.

- Each answer is a fact `followup.<role>.<answer>` (source client_answer,
  status proposed). A form question reads it, or one key of it
  (`followup.petitioner.home.city`). One answer can fill several forms.
- They are **suggestions** like any other source ("Client's answers"); the
  lawyer confirms each form answer. They are not strategy facts.
- A question the client was not asked (no job, lived 5 years in one place) is
  shown as "Left blank" for an "if any" question, for the lawyer to confirm.
- A test checks that every client answer a form reads is really asked.

## Forms

| Form | Edition | Questions mapped |
|---|---|---|
| I-130 | 04/01/24 | 134 |
| I-130A (spouse beneficiary) | 04/01/24 | 79 |

Some box names on the I-130A do not match their item (e.g. the box named
"CountryofBirth" for a city of residence). The map follows each box's own
description, and a test checks every box: its description must show the item
number given in the map.

## Confirm a part at once

"Confirm all" on a part confirms only the answers whose sources all agree
and fit the form. Answers that differ or are missing stay for the lawyer, one
by one.

## Not yet

- More than two earlier homes or jobs in 5 years: the client tells the firm in
  Messages; the lawyer adds them by hand.
- I-130A Part 3 (last job outside the U.S., if not listed) and signatures:
  completed by hand in the PDF.
- G-1145: blank PDF still to download.
- The red-team review. (The final filing approval, gate 3, is done: `docs/gate-3-final-filing.md`.)
