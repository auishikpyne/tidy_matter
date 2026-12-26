# Agent 2: Strategy (contract)

Status: draft for attorney review, 2026-11-22. Code follows this contract and
its eval (`evals/cases/strategy.yaml`).

## Job

After the interview, **recommend a path** to the lawyer and say why, with
every reason tied to exact official text. It always recommends, even when some
answers are missing: the gaps are listed as open points. The lawyer accepts it
(optionally noting their own changes) or rejects it with a reason (gate 1).
Only an accepted strategy lets the document list be sent.

Agent 2 does **not** decide the case. Code applies plain rules to the client's
answers: checked answers first; where an answer is not checked yet, the
client's own answer is used and clearly marked "not checked". Code also writes the short summary of those
results, and code throws away any sentence it cannot tie to a rule.

## Where the law comes from (source library)

`backend/verdikt/legal/library.json`, built by `python -m verdikt.legal.fetch`
from official publishers only:

| Source | Publisher | Version |
|---|---|---|
| U.S. Code, Title 8 (the INA): 8 U.S.C. 1101(b)(1), 1153(a)(2), (d), (h)(1), 1154(a)(1)(B)(i), (a)(2)(A), (c), (g), 1182(a)(2)(A), (a)(6)(C)(i), (a)(9)(A), (a)(9)(B) | Office of the Law Revision Counsel, U.S. House | Release point 119-142 |
| 8 CFR 204.1(a), 204.2(a) | eCFR (Office of the Federal Register / GPO) | As of 2026-11-19 |

Each passage keeps: its citation (and the INA number, read from the official
source note), the exact words, the official link, the version, the date copied,
and a sha256 fingerprint. Firms do not upload the core law; it is kept centrally.

## Rulebook

`backend/verdikt/legal/rulebook.py`. Each rule has a plain title and meaning,
the facts it uses, exact quotes from the library, and code that decides it.

| Rule | Uses | Sources |
|---|---|---|
| The petitioner has a green card | petitioner status | INA 204(a)(1)(B)(i)(I), INA 203(a)(2)(A), 8 CFR 204.2(a)(1) |
| The marriage is legally registered | marriage date, registered, certificate | 8 CFR 204.2(a)(2) |
| Every earlier marriage has legally ended | earlier marriages, how they ended | 8 CFR 204.2(a)(2) |
| The 5-year rule for a green card from an earlier marriage | earlier marriage, green card through it | INA 204(a)(2)(A), 8 CFR 204.2(a)(1)(i)(A) |
| The petitioner's criminal record | petitioner criminal history | INA 204(a)(1)(B)(i), second subclause (I) |
| The spouse abroad's immigration and criminal history | beneficiary history | INA 212(a)(2)(A)(i), (a)(6)(C)(i), (a)(9)(A)(ii), (a)(9)(B)(i) |
| Children who can be included | unmarried children under 21 | INA 101(b)(1), INA 203(d), 8 CFR 204.2(a)(4) |
| The spouse lives outside the U.S. | current country | 8 CFR 204.2(a)(3) |
| Form I-130 is the first filing | I-130 already filed | 8 CFR 204.1(a)(1) |

Outcomes: **Met**, **Not met**, **Does not apply**, **Lawyer must decide**
(the law needs judgment), **Not enough information** (names what is missing).

**Every rule is reviewed by a person** (you or an attorney) on the rule review
page, beside its exact source text. The review is tied to the rule's
fingerprint: its wording, quotes, the passage text and its code. If any of
these change, for example after the library is refreshed, the rule shows
"Review again" and no strategy can be confirmed until it is reviewed.

## What code decides

1. **Facts:** for each question, the answers the lawyer marked Correct; if none,
   the client's latest answer, marked "not checked yet". Answers marked Wrong
   or replaced are never used. Two checked answers that disagree: neither is used.
2. **Each rule** gives an outcome and a plain reason built from the facts.
3. **The path** (code, not AI):
   - any key rule **Not met** → "Not recommended: no F2A path" with the reason;
   - else → "Recommended: F2A. The green card holder files Form I-130; consular
     processing". Rules with **Not enough information** or **Lawyer must
     decide** are listed as "Still open".
   - The recommendation lists its **legal basis**: first the three passages the
     F2A path rests on most directly (8 U.S.C. 1153(a)(2), 8 CFR 204.1(a)(1),
     8 CFR 204.2(a)(3)), each with a plain line, its exact words (checked against
     the library on every run; a mismatch fails the run) and the official link;
     then every other citation its rules use.
4. **Recommended documents** come from a separate document rulebook,
   `backend/verdikt/legal/documents.py` (one list per case type). Each document
   names who gives it, why it is needed, and the exact words of the law that ask
   for it (for example 8 CFR 204.2(a)(2): photos, marriage certificate, proof
   earlier marriages ended; 8 CFR 204.1(g)(1)(vii): the green card), checked
   against the library like the rules. Documents the law text we hold does not
   name come from the firm's standard list and say so. Code decides from the
   accepted strategy's facts whether each is **Needed**, **If applicable** (an
   answer is missing) or not needed. They appear on the **Documents tab only
   after the strategy is accepted**; the lawyer adds all or some, removes what
   does not fit and adds their own; nothing is added alone. Each item on the list
   keeps its citation.
5. **Scope statement:** every strategy lists what was **not** checked (for
   example the marriage fraud bar, marriage during removal proceedings, the
   affidavit of support, visa waiting times), with citations where they exist.

## The summary (code, no AI since 2026-12-23)

Code writes the short summary from the rule results. An AI used to write it, but
a test showed that a sentence could say the opposite of a rule and still be kept
(plan problem 8). This agent now makes no AI call.

When a key rule is unknown, the path is **Needs more information** and the
strategy cannot be confirmed. A changed rule or law passage makes a confirmed
strategy out of date, as a changed answer does.

## Snapshot

Each strategy run is saved and never edited: the facts used (value, who
verified them), every rule result and fingerprint, every passage used (exact
text and sha256), the library versions, the summary, and the scope statement. A new run supersedes the old one.

## Gate 1: the lawyer's decision

**Reject** is always possible, with a reason (kept on the record); the lawyer
then corrects answers and prepares a new recommendation.

**Accept** (with an optional note of the lawyer's own changes) is possible only when:
- the client finished the interview and every answer is checked;
- every rule is reviewed at its current fingerprint;
- the strategy is the latest run and its facts still match the verified facts;
- they tick: "I have reviewed the client's answers and this strategy."

Both record their name, the time and the note (append-only gate decision).
Checking an answer changes the facts, so a recommendation built on unchecked
answers is prepared again before it can be accepted. The
document list can be sent only after the strategy is confirmed.

## Measured (eval)

**2026-12-23, summary written by code:** outcomes and path right in 15 of 15 cases. The results below are from the earlier AI summary.

Targets: rule outcomes and path 100%; quotes and citations 100%; unsupported
AI sentences kept 0, with every kept sentence read by a person.

Result 2026-11-22 (`evals/results/strategy_20261122-205628`, 15 cases, model
deepseek-v4-pro): outcomes **100%**, path **100%**, points to check and
suggested documents all correct, rulebook problems **0**. Summary: 47
sentences kept, 3 dropped (the checker is strict, for example "one point"
counts as a number), median 19 s. All kept sentences were read: none adds a
fact. An earlier run found the summary repeating "every key rule is met" when
a key rule needed the lawyer's decision; the cause was the code's own wording
of the path, now fixed.
