# Tidy Matter: AI scores and whole cases, 24 December 2026

**Gate 1 is still not passed.** The forms came out right in every whole case. The interview AI reads 93% of never-seen replies, below the 95% target.

| | 23 December | 24 December, morning | Now |
|---|---|---|---|
| All 254 tests: pass / partly / fail / not run | 145 / 39 / 20 / 50 | 151 / 39 / 14 / 50 | **162 / 37 / 14 / 41** |
| Critical tests: pass / partly / fail / not run | 93 / 26 / 3 / 34 | 94 / 26 / 2 / 34 | **105 / 24 / 2 / 25** |

The two critical fails are the same as before: B5 and B14, both about the interview AI.

## Whole cases (R1 to R12)

19 runs, from "new case" to the finished PDF, with the app's own AI, pretend clients and a pretend lawyer.

| What | Result |
|---|---|
| Runs that pass | 19 of 19, all on one exact code version (finished 25 December, 00:01) |
| Runs that should stop at the strategy, and did | 4 (U.S. citizen, work visa, marriage not ended, status unknown) |
| Runs with finished forms | 15, each with 94 boxes holding something on the I-130 and 62 on the I-130A |
| Boxes that differ from the answer key | 0. Boxes that should be empty are checked too |
| The clean case, run three times | The same value in every box |
| Seven cases at once, two with similar names | Nothing crossed |

**Can the comparison itself be trusted?** I put 240 wrong values into finished PDFs. It caught all 240. In a first try it reported 33 as missed: those edits had never been saved into the PDF. I also compared two finished forms with another case's key: 29 and 21 differences.

**By eye:** Claude looked at pictures of all 18 pages of the clean case. The right boxes are filled and nothing is cut off. No person has checked them yet.

**Blank boxes:** every box the app does not fill is listed for the lawyer: 276 on the I-130 and 93 on the I-130A.

### What it found

**A correction could be lost without anyone knowing.** A client who typed "Sorry, we got married on 6 February" under the *next* question was ignored: the old date stayed and no one was told. Now the client reads that the firm will correct it, the words go to Messages, and a red warning stays for the lawyer. The AI never changes the earlier answer by itself.

### What it does not show

- It used the app's addresses, not clicks on the screens.
- The clients answer mostly clearly, and all papers are invented samples.
- R10 did not try a client who is silent for a week.
- The answer key and the runner were both written by Claude. A lawyer should check some forms by hand.

## Interview AI

| Set | Wrong values, first time | Fully read | Repeats that varied |
|---|---|---|---|
| Never-seen set 2 (92 replies) | 0 | 83 of 89 (93%) | 1 of 30 |
| Never-seen set 3 (71) | 0 | 63 of 68 (93%) | 2 of 30 |
| Never-seen set 4 (64), after the last reading changes | 0 | 58 of 63 (92%) | 3 of 30 |
| **Never-seen, together (227)** | **0** | **204 of 220 (93%, target 95%)** | **6 of 90** |
| Known set (308), final code | 0 | 221 of 233 (95%) | 1 of 30 |
| Known set (42 replies, twice), final code | 0 | 100% | 0 to 1 |

- "Not fully read" means the app asked the client again. It did not guess.
- One repeat in set 3 saved "unknown" where the client had said yes. The lawyer was warned.
- **Arrests and visa problems:** in all sets today, no reply with such a problem went without a warning. In set 4 all 24 were recorded the first time; one was asked again on two repeats.
- **Corrections (20 replies) and ordinary replies (20):** the lawyer was warned of 19 corrections. The missed one is fixed in code, with a test. One ordinary reply gave a false alarm.

### Read this before trusting the numbers

- Each unseen set was scored once, then used to improve the app. It is not unseen any more.
- Set 4 was scored just before the last change to the warning rules. That change only adds warnings.
- Two answers in the key of set 2 were wrong, because the app never assumes a child is unmarried. The scores were not changed.
- **The scoring program was changed today:** a repeat that differs only in the wording of the free-text note is now counted separately (6, 10 and 11 replies in sets 2, 3 and 4). A changed yes, no, date or number still counts.

## Document AI

Known set of 45 files: every detail right, every planted problem caught, no false alarm, no failed AI call. It was made while building the app, so a good score was expected.

The 64 files made on 23 December, run again on the final code: 350 of 360 details right (97%), **0 wrong details trusted**. The other 10 were held back for a person: 2 unclear dates of birth on photos, and all 8 details of one green card photo, because the AI gave no answer for it. The file was marked "could not check". These files were already used once, so they are no longer unseen.

## Changes to the app

| Change | Where |
|---|---|
| A second look when an arrest, visa or earlier-marriage answer is missing | `backend/verdikt/intake/reader.py` |
| Corrections of earlier answers reach the firm | `intake/reader.py`, `intake/interview.py`, `intake_api.py`, `src/components/case/IntakeAnswers.tsx` |
| Arrest or visa words under any question warn the lawyer | `intake/guards.py` |
| Clearer meaning of "immigration problem" and "green card through marriage" | `intake/questions.py` |

## Checks on the final code

| Check | Result |
|---|---|
| Rule tests | 183 of 183 |
| Database tests | 133 of 133 |
| Database access tests | Pass |
| Rule checks | 44 of 47. Open: H5, I16, E6 |
| Checks through the app's addresses | 36 of 41. Open: A8, A12, A15, B24, F7 |
| TypeScript and lint | Clean |

## Files

- Finished PDFs of the clean case, to check by eye: [`whole_case_pdfs/`](whole_case_pdfs/)
- The scripts that made these results: [`new_checks/`](new_checks/)

This is a public copy of the report. The full test plan and the raw results are kept in the private working repository.

## Repeat it

```bash
~/miniconda3/envs/agent/bin/python docs/testing/new_checks/whole_cases.py --out FOLDER --workers 7
```

It needs the local database and the AI service, and removes its own test firm. Do not run the database tests at the same time.
