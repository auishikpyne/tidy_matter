# Agent 1: Intake interview (contract)

Status: draft for attorney review, 2026-11-21. Code is written only after
this contract and its eval (`evals/cases/intake.yaml`) are agreed.

## Job

Ask the invited client a short set of questions about their case, one at a
time, and turn each answer into **typed facts with their source**. The firm
sees every fact with the client's exact words and verifies it.

Agent 1 does **not** give legal advice, decide eligibility, or choose a
strategy. It collects facts and says plainly when something is unclear.

## Who answers

By default the **petitioner** (the spouse in the U.S.), who usually contacts
the firm. The beneficiary can also answer; the same questions are then
worded for them. Each fact is stored against the person it describes
(petitioner or beneficiary), not the person typing.

## Questions (F2A consular, I-130 stage)

Chosen by the firm side, 2026-11-21. Asked of the petitioner:

| # | Question | Facts recorded | Why it matters |
|---|---|---|---|
| 1 | What is your current immigration status in the United States? Are you a U.S. citizen or a green card holder? | `petitioner.immigration_status`: `permanent_resident` / `us_citizen` / `other` / `unknown` | Decides the category. A citizen means a different case type: flagged. |
| 2 | When and where did you get married? Is your marriage legally registered, and do you have a marriage certificate? | `marriage.date`, `marriage.city`, `marriage.country`, `marriage.legally_registered`, `marriage.certificate_available` | Only a legally valid marriage qualifies; the certificate is a core document. |
| 3 | Have you or your spouse ever been married before? If yes, how did the previous marriage legally end? | `petitioner.had_prior_marriage`, `beneficiary.had_prior_marriage`, `*.prior_marriage_ended_how` | Earlier marriages must have legally ended. **Follow-up when the petitioner was married before and has a green card:** "Did you get your green card through that earlier marriage?" → `petitioner.lpr_through_prior_marriage` (INA 204(a)(2)). |
| 4 | Has your spouse ever applied for a U.S. visa or had immigration issues: visa denials, overstays, deportations, or unauthorized employment? | `beneficiary.us_immigration_issues` (yes/no) + details | Possible inadmissibility: always reviewed by the attorney. |
| 5 | Have you or your spouse ever been arrested, charged, or convicted of a crime, in any country, even if it was dismissed? | `petitioner.criminal_history`, `beneficiary.criminal_history` (yes/no) + details | Both matter: the beneficiary's for admissibility, the petitioner's for petition eligibility (for example offenses against minors). |
| 6 | Do you or your spouse have any children? What are their ages, are they unmarried, and will they immigrate with your spouse? | `beneficiary.children_unmarried_under_21` (count), `children.will_immigrate` | Unmarried children under 21 can be included in the F2A case. |
| 7 | What is your current employment status and annual household income? How many people live in your household? | `petitioner.employment_status`, `petitioner.annual_income` (USD), `household.size` | The I-864 sponsorship check. Never estimated: missing stays "not assessed"; tax records confirm it later. |
| 8 | Where is your spouse living now (country and city)? Have you already filed Form I-130? | `beneficiary.current_country`, `beneficiary.current_city`, `beneficiary.in_united_states`, `case.i130_already_filed` (+ receipt number) | Consular processing assumes the spouse is abroad; inside the U.S. is flagged. A filed I-130 changes what the firm does next. |

Not asked of the client: "consular processing or adjustment of status?"
That is a legal strategy choice for the attorney (Agent 2 and gate 1). The
spouse's location (question 8) is the fact that strategy needs.

## Rules (enforced in code, not left to the model)

1. **One question at a time,** in the order above. The 204(a)(2) follow-up
   in question 3 is asked only when it applies.
2. **The model reads the meaning; code checks the result.** The model returns
   a fixed structure. Code then validates it: real dates, a known country,
   counts as whole numbers, yes/no only from the allowed values.
3. **Yes/no is recorded only when the answer says so.** "No, but I was
   arrested once" is a **yes**: the substance wins over the first word.
4. **Never guess.** "I don't know" is recorded as `unknown` and flagged for
   the attorney, not turned into yes or no.
5. **Unclear answer → follow-up question.** For example a date like 03/12/2023
   (March or December?), "last year" (which year?), "he lives in America"
   (status unknown). At most two follow-ups; then the fact is marked
   **unclear** for the attorney and the interview moves on.
6. **A question back is not an answer.** "What do you mean?" gets a plain
   explanation and the same question again; nothing is recorded.
7. **Legal questions are not answered.** "Will my visa be approved?" gets:
   "Your attorney will answer that" and the interview continues.
8. **Every fact keeps its source:** the question, the client's exact words,
   the time, and the AI run that read it. Stored in `verdikt.facts` as
   `proposed`; only firm staff can mark a fact `verified`.
9. **Fail closed.** If the model fails or returns something invalid, nothing
   is recorded from that answer; the client is asked to try again, and the
   run is logged as failed.
10. **Attorney flags** are raised for: a U.S. citizen petitioner, a
    marriage not legally registered, an earlier marriage not legally ended,
    a green card through an earlier marriage, any yes on questions 4 or 5,
    a beneficiary inside the U.S., an I-130 already filed, any `unknown`,
    and any fact left unclear. A flag stays when staff reject the answer it
    came from (rejecting "yes, I was arrested" never hides the warning), and
    a rejected answer adds its own "follow up with the client" flag.
    When the AI cannot place the client's words about an arrest or a visa
    problem, the client is asked again **and** the lawyer is warned. A later
    "no" does not remove that warning.
    **A legal question from the client** ("will she be refused?") is put in
    Messages as a new, unread message and shown under "For the attorney",
    until the firm writes back (2026-12-24).
11. **Approximate numbers stay approximate.** "Around 50,000" is recorded as
    50000 with an `approximate` flag; tax records confirm it later.
12. **A reply to a follow-up is read with that follow-up.** The reader sees the
    assistant's last message and what is already recorded, so "she also never"
    after "Has your wife ever been arrested?" keeps its meaning. A follow-up
    never suggests a value ("like March 5, 2021?"): unclear dates always get
    the same neutral example, written by code.

13. **Code checks the AI's reading** (`intake/guards.py`, 2026-12-23): who the
    quoted words are about, and whether the number of children fits the ages the
    client wrote. If they do not fit, nothing is recorded and the client is asked.
14. **The client only sees questions written in code,** never the AI's own words.
15. **The firm can enter or correct an answer** on the Interview answers tab, with
    a note. The old answer is kept as superseded, with who confirmed it.

16. **A second look for risks** (2026-12-24). When an arrest, visa, earlier-marriage or
    "green card through marriage" answer is still missing after the first reading, the AI
    reads the reply once more for that point only. It fills gaps, never changes an answer,
    and passes the same code checks. A "no" about an arrest or a visa problem is never
    taken from the second look: the client is asked again.
17. **A correction of an earlier answer is never lost** (2026-12-24, found by whole case R10).
    "Sorry, we got married on 6 February" typed under the next question changes nothing by
    itself. The client reads "Your law firm will see this and correct your earlier answer",
    the words go to Messages, and a red warning with the words stays under "For the attorney".
    A person makes the change. The AI marks it and must show the client's words; plain
    correction words ("I made a mistake", "wrong date") are also caught by code.
18. **Risk words count under every question** (2026-12-24). An arrest, an overstay or a refused
    visa typed under another question warns the lawyer, unless an answer already says yes to it.

## How the interview runs (code, `backend/verdikt/intake/interview.py`)

- One interview per case. Each invited spouse sees only their own
  conversation; whoever answers a question first fills it for the case.
- Next question = the first one that applies and still misses a required
  fact. Questions already answered are skipped.
- One reply at a time per case (a database lock), so double taps or both
  spouses answering at once cannot mix answers up.
- A correction adds a new fact that supersedes the old one; nothing is
  overwritten.
- When the last question is answered the interview is finished for good,
  the case moves from "intake" to "strategy review", and the client's
  document list appears once the firm approves it.
- Every reply is logged as an AI run (model, outcome, facts, what code
  refused). The conversation itself can never be edited or deleted.

## Output

For each answer: the facts recorded (field, value, exact quote), or the
follow-up question, or "unclear" flags. When all questions are done: the
case moves on and the firm sees an "Intake answers" summary with flags.

## Eval (must pass before use)

`evals/cases/intake.yaml`: client replies, including the ones the old agent
got wrong, with the facts that must come out.

| Metric | Target |
|---|---|
| Facts read correctly | ≥ 95% |
| Wrong value recorded as if certain | **0** |
| Unclear answers that get a follow-up or a flag (instead of a guess) | 100% |
| Questions back recorded as answers | 0 |
| Model failures that record anything | 0 |
